import json
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from . import captions as caption_tools
from . import timing
from .models import Plan, Settings, validate_settings
from .storage import asset_path

EXTENSIONS = {".mp4", ".mov", ".mkv", ".webm", ".avi", ".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg"}
IMAGES = {".png", ".jpg", ".jpeg", ".webp"}
EXTENSIONS |= IMAGES


def run(args: list[str], timeout: int = 7200, cwd=None):
    from . import jobs
    deadline = time.monotonic() + timeout
    try:
        with subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, errors="replace", cwd=cwd) as process:
            while True:
                try:
                    out, err = process.communicate(timeout=0.5)
                    break
                except subprocess.TimeoutExpired:
                    # Parar corta el trabajo en el acto, no al terminar el corte.
                    if jobs.cancelled():
                        process.kill()
                        process.communicate()
                        raise ValueError("Cancelado") from None
                    if time.monotonic() > deadline:
                        process.kill()
                        process.communicate()
                        raise
        if process.returncode:
            raise subprocess.CalledProcessError(process.returncode, args, out, err)
        return subprocess.CompletedProcess(args, 0, out, err)
    except FileNotFoundError:
        raise ValueError("Instala FFmpeg y ffprobe y añádelos al PATH") from None
    except subprocess.TimeoutExpired:
        raise ValueError("El proceso de vídeo ha superado el tiempo máximo") from None
    except subprocess.CalledProcessError as exc:
        if exc.returncode < 0:
            raise ValueError("El servidor ha cortado el trabajo, casi siempre por falta de memoria. Prueba con menos cortes o con la vista previa.") from None
        # Local paths may occur here; never include API secrets in command arguments.
        raise ValueError("FFmpeg/ffprobe: " + exc.stderr[-1800:]) from None


def probe(path: Path) -> dict:
    result = json.loads(run(["ffprobe", "-v", "error", "-show_format", "-show_streams", "-of", "json", str(path)], timeout=60).stdout)
    streams = result.get("streams", [])
    if path.suffix.lower() in IMAGES:
        picture = next((s for s in streams if s["codec_type"] == "video"), None)
        width, height = int((picture or {}).get("width", 0)), int((picture or {}).get("height", 0))
        if not 0 < width <= 12000 or not 0 < height <= 12000:
            raise ValueError("No se ha podido leer esa imagen")
        return {"duration": 5.0, "has_video": False, "has_audio": False, "is_image": True, "width": width, "height": height}
    duration = float(result.get("format", {}).get("duration", 0))
    if not 0 < duration < 86400:
        raise ValueError("El archivo necesita una duración válida inferior a 24 horas")
    pictures = [s for s in streams if s["codec_type"] == "video" and not s.get("disposition", {}).get("attached_pic")]
    video = bool(pictures)
    audio = any(s["codec_type"] == "audio" for s in streams)
    if not video and not audio:
        raise ValueError("No se ha encontrado vídeo ni audio")
    result = {"duration": duration, "has_video": video, "has_audio": audio}
    if video:
        width, height = int(pictures[0].get("width", 0)), int(pictures[0].get("height", 0))
        # Phones store landscape frames plus a rotation; FFmpeg applies it when decoding.
        turn = next((abs(int(float(d["rotation"]))) for d in pictures[0].get("side_data_list", []) if "rotation" in d), 0)
        result.update(width=height, height=width) if turn % 180 == 90 else result.update(width=width, height=height)
    return result


def is_vertical(project: dict, plan: Plan) -> bool:
    """Orientation of the whole edit. Independent clips are always vertical."""
    choice = project["settings"].get("format", "horizontal")
    if choice != "auto":
        return choice == "vertical"
    assets = {a["id"]: a for a in project["assets"]}
    first = next((assets[s.asset_id] for s in plan.segments if assets[s.asset_id]["has_video"]), None)
    return bool(first and first.get("height", 0) > first.get("width", 0))


def resize(width: int, height: int, fit: str) -> str:
    if fit == "crop":
        return f"scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height},setsar=1,fps=25"
    return f"scale={width}:{height}:force_original_aspect_ratio=decrease,pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:color=0x10121a,setsar=1,fps=25"


def look(segment, duration: float, width: int, height: int) -> str:
    """Zoom, color y fundidos de un corte. El panel hace las mismas cuentas con CSS."""
    filters = []
    zoom = segment.zoom
    if zoom and (zoom.start > 1 or zoom.end > 1):
        # Se amplía antes para que el movimiento no vaya a saltos de un píxel.
        frames = max(1, round(duration * 25) - 1)
        filters += [f"scale={width * 2}:{height * 2}", f"zoompan=z='{zoom.start}+({zoom.end}-{zoom.start})*min(on/{frames},1)'"
                    f":x='(iw-iw/zoom)*{zoom.x}':y='(ih-ih/zoom)*{zoom.y}':d=1:s={width}x{height}:fps=25", "setsar=1"]
    color = segment.color
    if color and (color.brightness != 1 or color.contrast != 1):
        level = f"clip((val*{color.brightness}-127.5)*{color.contrast}+127.5,0,255)"
        filters += ["format=gbrp", f"lutrgb=r='{level}':g='{level}':b='{level}'"]
    if color and color.saturation != 1:
        # La matriz de saturate() en CSS: así el gris de cada color es el mismo que en el panel.
        s, luma = color.saturation, (0.213, 0.715, 0.072)
        rows = ":".join(f"{out}{src}={luma[n] * (1 - s) + (s if out == src else 0):.4f}" for out in "rgb" for n, src in enumerate("rgb"))
        filters += ["format=gbrp", f"colorchannelmixer={rows}"]
    if segment.fade_in > 0:
        filters.append(f"fade=t=in:st=0:d={min(segment.fade_in, duration)}:color={segment.fade_color}")
    if segment.fade_out > 0:
        size = min(segment.fade_out, duration)
        filters.append(f"fade=t=out:st={duration - size}:d={size}:color={segment.fade_color}")
    return "".join("," + item for item in filters)


def caption_position(project: dict, plan: Plan, cues, settings: Settings, width: int, height: int) -> str | None:
    """Con position auto: si una cara cae en la franja de abajo, los subtitulos van arriba para todo el tramo."""
    style = settings.caption_style
    top_title = any(item.kind == "text" and float(item.y) < 0.45 for item in plan.overlays)
    if style.position != "auto":
        # Un título arriba y subtítulos arriba se pisan: los subtítulos bajan.
        return "bottom" if style.position == "top" and top_title else None
    from . import analysis
    if not cues:
        return "bottom"
    # Cara detectada en tiempo del montaje; solo se mira si hay ficha guardada.
    starts = timing.segment_starts(plan)
    faces = []
    assets = {a["id"]: a for a in project["assets"]}
    for index, segment in enumerate(plan.segments):
        ficha = analysis.cached(assets.get(segment.asset_id, {}))
        if ficha:
            for face in ficha.get("faces", []):
                if segment.start - 0.2 <= float(face["t"]) <= segment.end + 0.2:
                    at = starts[index] + (min(max(float(face["t"]), segment.start), segment.end) - segment.start) / timing.segment_speed(segment)
                    if float(face.get("y", 0)) + float(face.get("h", 0)) > 0.58:
                        faces.append(at)
    if top_title:
        return "bottom"
    if any(cue["start"] - 0.2 <= at <= cue["end"] + 0.2 for cue in cues for at in faces):
        return "top"
    return "bottom"


def compose(project: dict, plan: Plan, settings: Settings, cues, width: int, height: int, work: Path, first_input: int) -> tuple[list[str], str]:
    """Imágenes, tomas de apoyo, títulos y subtítulos encima del montaje, en ese orden."""
    assets = {a["id"]: a for a in project["assets"]}
    inputs, chain, current = [], [], "0:v"
    visual = [o for o in plan.overlays if o.kind in ("image", "video")]
    for number, item in enumerate(visual):
        index = first_input + number
        if item.kind == "video":
            # Toma de apoyo: imagen del archivo encima; la voz del montaje sigue debajo.
            duration = max(0.1, item.end - item.start)
            inputs += ["-t", str(duration), "-i", str(asset_path(project["id"], assets[item.asset_id]))]
            scale = max(2, round(width * item.size / 100))
            chain.append(f"[{index}:v]scale={scale}:-2,setsar=1,setpts=PTS-STARTPTS+{item.start}/TB[video{number}]")
            chain.append(f"[{current}][video{number}]overlay=x={round(width * item.x)}-w/2:y={round(height * item.y)}-h/2:eof_action=pass:enable='between(t,{item.start},{item.end})'[v{number}]")
        else:
            inputs += ["-loop", "1", "-framerate", "25", "-t", str(item.end), "-i", str(asset_path(project["id"], assets[item.asset_id]))]
            fade = f",fade=t=in:st={item.start}:d=0.25:alpha=1,fade=t=out:st={max(item.start, item.end - 0.25)}:d=0.25:alpha=1" if item.fade else ""
            chain.append(f"[{index}:v]format=rgba,scale={max(2, round(width * item.size / 100))}:-1{fade}[i{number}]")
            chain.append(f"[{current}][i{number}]overlay=x={round(width * item.x)}-w/2:y={round(height * item.y)}-h/2:eof_action=pass:enable='between(t,{item.start},{item.end})'[v{number}]")
        current = f"v{number}"
    texts = [o for o in plan.overlays if o.kind == "text"]
    burned = []
    if texts:
        (work / "titles.ass").write_text(caption_tools.titles_ass(texts, width, height), encoding="utf-8")
        burned.append("subtitles=titles.ass:fontsdir=fonts")
    if cues:
        position = caption_position(project, plan, cues, settings, width, height)
        (work / "subtitles.ass").write_text(caption_tools.ass(cues, settings.caption_style, width, height, position=position), encoding="utf-8")
        burned.append("subtitles=subtitles.ass:fontsdir=fonts")
    if burned:
        shutil.copytree(caption_tools.FONTS, work / "fonts")
        chain.append(f"[{current}]{','.join(burned)}[vout]")
        current = "vout"
    if not chain:
        return [], ""
    chain.append(f"[{current}]format=yuv420p[outv]")
    return inputs, ";".join(chain)


XFADE = {"mix": "dissolve", "slide": "slideleft", "zoom": "zoomin", "fade": "fadeblack"}


def join_with_transitions(plan: Plan, parts: list[Path], starts: list[float], transitions, total: float, work: Path, preview: bool) -> None:
    """Une los cortes en joined.mp4 abriendo como mucho dos videos a la vez.

    Un solo ffmpeg con todos los cortes gasta unos 120 MB por corte en 1080p y agota la memoria.
    Aqui cada cruce es un trozo propio y el resto de cada corte otro; los limites van en fotogramas enteros.
    """
    rate = 25
    encode = ["-an", "-c:v", "libx264", "-preset", "ultrafast" if preview else "fast", "-crf", "27" if preview else "21", "-threads", "2", "-pix_fmt", "yuv420p"]
    base = ["ffmpeg", "-nostdin", "-v", "error", "-y", "-threads", "2"]
    begin = [round(at * rate) for at in starts]
    overlap = [0] + [round(seconds * rate) for _index, seconds, _at in transitions] + [0]
    finish = [begin[n + 1] + overlap[n + 1] for n in range(len(parts) - 1)] + [round(total * rate)]
    # Un corte sin fotogramas propios (menos de 1/25 s) no rompe el montaje.
    size = [max(0, end - start) for start, end in zip(begin, finish)]

    def clip(source: str, name: str, first: int, last: int) -> str:
        # Mismo reloj en todos los trozos; si al corte le falta un fotograma se repite el ultimo.
        return f"[{source}]fps={rate},tpad=stop_mode=clone:stop=3,trim=start_frame={first}:end_frame={last},setpts=PTS-STARTPTS,fps={rate},settb=AVTB,setsar=1[{name}]"

    pieces = []
    for number, part in enumerate(parts):
        cross = min(overlap[number], size[number], size[number - 1]) if number else 0
        if cross > 0:
            transition = plan.segments[number].transition
            kind = XFADE.get(transition.type if transition else "mix", "dissolve")
            name = f"cross-{number:04d}.mp4"
            run(base + ["-i", parts[number - 1].name, "-i", part.name, "-filter_complex_threads", "1", "-filter_complex",
                        clip("0:v", "a", size[number - 1] - cross, size[number - 1]) + ";" + clip("1:v", "b", 0, cross)
                        + f";[a][b]xfade=transition={kind}:duration={cross / rate:.3f}:offset=0,fps={rate}[v]",
                        "-map", "[v]", "-frames:v", str(cross), *encode, name], cwd=work)
            pieces.append(name)
        first, last = cross, size[number] - overlap[number + 1]
        if last > first:
            name = f"body-{number:04d}.mp4"
            run(base + ["-i", part.name, "-filter_complex_threads", "1", "-filter_complex", clip("0:v", "v", first, last), "-map", "[v]", "-frames:v", str(last - first), *encode, name], cwd=work)
            pieces.append(name)
    (work / "concat.txt").write_text("\n".join(f"file '{name}'" for name in pieces), encoding="utf-8")

    # El sonido de todos los cortes cabe de sobra: aqui no se abre ningun video.
    args, chain, current = list(base), [], "a0n"
    for part in parts:
        args += ["-vn", "-i", part.name]
    for number in range(len(parts)):
        chain.append(f"[{number}:a]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,asetpts=PTS-STARTPTS[a{number}n]")
    for index, seconds, _at in transitions:
        chain.append(f"[{current}][a{index}n]" + (f"acrossfade=d={seconds:.3f}:c1=tri:c2=tri" if seconds > 0 else "concat=n=2:v=0:a=1") + f"[xa{index}]")
        current = f"xa{index}"
    run(args + ["-filter_complex", ";".join(chain), "-filter_complex_threads", "1", "-map", f"[{current}]", "-t", f"{total:.3f}", "-c:a", "aac", "-ac", "2", "-ar", "48000", "sound.m4a"], cwd=work)
    run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", "concat.txt", "-i", "sound.m4a", "-map", "0:v:0", "-map", "1:a:0", "-c", "copy", "joined.mp4"], cwd=work)


def render(project: dict, plan: Plan, target: Path, vertical=False, preview=True, cues=None, timeline_start=0.0, progress=None, clip=True, square=False):
    from . import audio as audio_effects
    if not plan.segments:
        raise ValueError("Añade al menos un corte al montaje")
    if preview:
        width, height = ((270, 480) if clip else (480, 854)) if vertical else ((480, 480) if square else (854, 480))
    else:
        width, height = (1080, 1920) if vertical else ((1080, 1080) if square else (1920, 1080))
    assets = {a["id"]: a for a in project["assets"]}
    settings = validate_settings(Settings.model_validate(project["settings"]), project["assets"])
    music = assets.get(settings.music.asset_id)
    duration_total = timing.plan_length(plan)
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="render-", dir=target.parent) as directory:
        work = Path(directory)
        pieces = []
        for number, segment in enumerate(plan.segments):
            source = assets[segment.asset_id]
            duration = timing.segment_length(segment)
            if progress:
                progress(f"Corte {number + 1} de {len(plan.segments)}")
            args = ["ffmpeg", "-nostdin", "-v", "error", "-y", "-threads", "2"]
            if source["has_video"]:
                args += ["-ss", str(segment.start), "-i", str(asset_path(project["id"], source))]
            else:
                args += ["-f", "lavfi", "-i", f"color=c=0x10121a:s={width}x{height}:r=25"]
            audio = assets[segment.audio_id] if segment.audio_id else source
            audio_start = segment.audio_start if segment.audio_start is not None else segment.start
            if audio["has_audio"]:
                args += ["-ss", str(audio_start), "-i", str(asset_path(project["id"], audio))]
            else:
                args += ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"]
            output = work / f"part-{number:04d}.mp4"
            # Micro fundido de audio en cada corte (solo montajes nuevos) para que no haya chasquidos.
            fade = min(0.012, duration / 4) if settings.audio_profile != "legacy" else 0
            fades = f",afade=t=in:st=0:d={fade:.4f},afade=t=out:st={max(0, duration - fade):.4f}:d={fade:.4f}" if fade > 0.001 else ""
            args += ["-t", str(duration), "-map", "0:v:0", "-map", "1:a:0", "-vf", f"setpts=(PTS-STARTPTS)/{segment.speed}," + resize(width, height, project["settings"]["fit"]) + look(segment, duration, width, height),
                     "-af", "aresample=48000" + (f",atempo={segment.speed}" if segment.speed != 1 else "") + fades, "-c:v", "libx264", "-preset", "ultrafast" if preview else "fast", "-crf", "27" if preview else "21",
                     "-threads", "2", "-filter_threads", "1", "-pix_fmt", "yuv420p", "-c:a", "aac", "-ac", "2", "-ar", "48000", str(output)]
            run(args)
            pieces.append(f"file '{output.name}'")
        joined = [(work / f"part-{number:04d}.mp4") for number in range(len(plan.segments))]
        starts = timing.segment_starts(plan)
        transitions = [(index, timing.transition_seconds(plan.segments[index], plan.segments[index - 1]), starts[index])
                       for index in range(1, len(plan.segments))]
        if any(seconds > 0 for _index, seconds, _at in transitions):
            join_with_transitions(plan, joined, starts, transitions, duration_total, work, preview)
        else:
            (work / "concat.txt").write_text("\n".join(pieces), encoding="utf-8")
            run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", "concat.txt", "-c", "copy", "joined.mp4"], cwd=work)
        # Enhance the dialogue before mixing so music never enters the denoiser.
        source = "joined.mp4"
        if settings.voice_enhancement != "off":
            voice = audio_effects.voice_filter(settings, work)
            run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", source, "-map", "0:v:0", "-map", "0:a:0", "-c:v", "copy", "-af", voice, "-c:a", "aac", "voice.mp4"], cwd=work)
            source = "voice.mp4"
        args = ["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", source]
        if music:
            # Decode once to PCM: MP3 container padding must not shift loop/beat timing.
            music_path = work / "music.wav"
            run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(asset_path(project["id"], music)), "-vn", "-ac", "2", "-ar", "48000", "-c:a", "pcm_s16le", str(music_path)])
            music = {**music, "duration": probe(music_path)["duration"]}
            if settings.music.loop:
                args += ["-stream_loop", "-1"]
            args += ["-i", "music.wav"]
        extra, picture = compose(project, plan, settings, cues, width, height, work, 2 if music else 1)
        mix = audio_effects.mix_filter(settings, duration_total, music, timeline_start)
        args += extra + ["-filter_complex_threads", "1", "-filter_complex", mix + (";" + picture if picture else ""), "-map", "[outv]" if picture else "0:v:0", "-map", "[outa]", "-t", str(duration_total)]
        if picture:
            args += ["-c:v", "libx264", "-preset", "ultrafast" if preview else "fast", "-crf", "25" if preview else "21", "-threads", "2", "-filter_threads", "1"]
        else:
            args += ["-c:v", "copy"]
        args += ["-c:a", "aac", "-movflags", "+faststart", str(target.resolve())]
        run(args, cwd=work)
    if cues:
        target.with_suffix(".srt").write_text(srt(cues), encoding="utf-8")
        target.with_suffix(".ass").write_text(
            caption_tools.ass(cues, settings.caption_style, width, height), encoding="utf-8")


def timeline_cues(project: dict, plan: Plan) -> list[dict]:
    """Subtitulos en tiempo de montaje: primero subtitles, luego captions antiguos."""
    if plan.subtitles is not None:
        return timing.project_subtitles(plan, plan.subtitles)
    if plan.captions is not None:
        return sorted([cue.model_dump() for cue in plan.captions], key=lambda cue: cue["start"])
    assets = {a["id"]: a for a in project["assets"]}
    cues = []
    starts = timing.segment_starts(plan)
    for index, segment in enumerate(plan.segments):
        source = assets[segment.audio_id or segment.asset_id]
        begin = (segment.audio_start if segment.audio_start is not None else segment.start) if segment.audio_id else segment.start
        duration = segment.end - segment.start
        cursor = starts[index]
        for item in source.get("analysis", {}).get("transcript", []):
            left, right = max(begin, item["start"]), min(begin + duration, item["end"])
            if right > left and item.get("text", "").strip():
                cues.append({"start": cursor + (left - begin) / segment.speed, "end": cursor + (right - begin) / segment.speed, "text": item["text"]})
    return sorted(cues, key=lambda cue: cue["start"])


def thumbnail(project: dict, asset: dict) -> Path:
    directory = asset_path(project["id"], asset).parent.parent / "thumbnails"
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / f"{asset['id']}.png"
    if target.exists():
        return target
    # Unique temporary names keep simultaneous browser requests from sharing an output.
    with tempfile.TemporaryDirectory(dir=directory) as work:
        temp = Path(work) / "thumb.png"
        args = ["ffmpeg", "-nostdin", "-v", "error", "-y", "-t", "30", "-i", str(asset_path(project["id"], asset))]
        if asset["has_video"] or asset.get("is_image"):
            args += ["-vf", "scale=360:204:force_original_aspect_ratio=increase,crop=360:204", "-frames:v", "1"]
        else:
            args += ["-filter_complex", "[0:a]aformat=channel_layouts=mono,showwavespic=s=360x204:colors=0x9a81ed", "-frames:v", "1"]
        args += ["-threads", "1", "-filter_threads", "1", "-filter_complex_threads", "1", str(temp)]
        run(args, timeout=120)
        temp.replace(target)
    return target


def frame(project: dict, asset: dict, second: float) -> Path:
    """One small JPEG of a source, cached. `second` belongs to the source file."""
    if not asset["has_video"]:
        raise ValueError("Ese archivo no tiene imagen")
    tick = round(max(0.0, min(second, asset["duration"] - 0.1)) * 2)
    directory = asset_path(project["id"], asset).parent.parent / "frames" / asset["id"]
    target = directory / f"{tick:06d}.jpg"
    if target.exists():
        return target
    directory.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=directory) as work:
        temp = Path(work) / "frame.jpg"
        run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-ss", str(tick / 2), "-i", str(asset_path(project["id"], asset)), "-frames:v", "1",
             "-vf", "scale=320:320:force_original_aspect_ratio=decrease", "-q:v", "5", "-threads", "1", str(temp)], timeout=60)
        if not temp.exists():
            raise ValueError("No se ha podido leer ese fotograma")
        temp.replace(target)
    return target


def srt(cues: list[dict]) -> str:
    def clock(seconds):
        ms = round(seconds * 1000)
        return f"{ms // 3600000:02}:{ms // 60000 % 60:02}:{ms // 1000 % 60:02},{ms % 1000:03}"
    return "\n\n".join(f"{n}\n{clock(c['start'])} --> {clock(c['end'])}\n{c['text']}" for n, c in enumerate(cues, 1)) + "\n"
