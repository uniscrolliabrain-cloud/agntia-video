#!/usr/bin/env python3
"""Genera material de prueba sintetico (sin personas reales) bajo demanda.

Uso: python scripts/make_test_media.py --out /tmp/agntia-test-media
No sube nada a ningun sitio. La voz es una senal sintetica (no TTS): piper-tts
quedo como NOT_RUN porque no hay modelo de voz con licencia comprobada.
Las caras son dibujos sinteticos; el detector Haar puede o no verlas.
"""
from __future__ import annotations

import argparse
import math
import shutil
import struct
import subprocess
import sys
import wave
from pathlib import Path

W, H = 540, 960


def ffmpeg(*args: str) -> None:
    cmd = [shutil.which("ffmpeg") or "ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *args]
    subprocess.run(cmd, check=True)


def ppm(path: Path, width: int, height: int) -> None:
    """Dibuja una cara sintetica sencilla en PPM."""
    data = bytearray([30, 34, 48] * width * height)
    def put(x: int, y: int, rgb: tuple[int, int, int]) -> None:
        if 0 <= x < width and 0 <= y < height:
            i = (y * width + x) * 3
            data[i:i + 3] = bytes(rgb)
    cx, cy = width // 2, height // 2
    def ellipse(ex: int, ey: int, rx: int, ry: int, rgb: tuple[int, int, int]) -> None:
        for y in range(max(0, ey - ry), min(height, ey + ry + 1)):
            dx = rx * math.sqrt(max(0.0, 1 - ((y - ey) / max(1, ry)) ** 2))
            for x in range(max(0, int(ex - dx)), min(width, int(ex + dx) + 1)):
                put(x, y, rgb)
    # pelo, cara, ojos, cejas, nariz y boca
    ellipse(cx, int(cy - height * 0.05), int(width * 0.27), int(height * 0.30), (40, 28, 24))
    ellipse(cx, cy, int(width * 0.21), int(height * 0.24), (224, 178, 140))
    for side in (-1, 1):
        ex = cx + side * int(width * 0.085)
        ellipse(ex, cy - int(height * 0.035), int(width * 0.042), int(height * 0.020), (250, 250, 250))
        ellipse(ex, cy - int(height * 0.035), int(width * 0.020), int(height * 0.020), (35, 28, 30))
        ellipse(ex, cy - int(height * 0.080), int(width * 0.050), int(height * 0.009), (50, 35, 30))
    ellipse(cx, cy + int(height * 0.045), int(width * 0.018), int(height * 0.045), (196, 143, 108))
    ellipse(cx, cy + int(height * 0.125), int(width * 0.080), int(height * 0.020), (150, 55, 55))
    Path(path).write_bytes(f"P6\n{width} {height}\n255\n".encode() + bytes(data))


def product_ppm(path: Path, width: int, height: int, bg: tuple[int, int, int]) -> None:
    data = bytearray(list(bg) * width * height)
    def rect(x0: int, y0: int, x1: int, y1: int, rgb: tuple[int, int, int]) -> None:
        for y in range(max(0, y0), min(height, y1)):
            for x in range(max(0, x0), min(width, x1)):
                i = (y * width + x) * 3
                data[i:i + 3] = bytes(rgb)
    cx = width // 2
    rect(cx - width // 10, height // 4, cx + width // 10, height * 3 // 4, (245, 230, 200))
    rect(cx - width // 16, height // 8, cx + width // 16, height // 4, (90, 60, 40))
    rect(cx - width // 8, height // 2, cx + width // 8, height // 2 + height // 8, (220, 170, 70))
    Path(path).write_bytes(f"P6\n{width} {height}\n255\n".encode() + bytes(data))


def wav_voice(path: Path, seconds: float, base: float, seed: float = 0.0) -> None:
    """Voz sintetica: armonicos con pausas, 'eh' y volumen irregular."""
    rate = 48000
    total = int(seconds * rate)
    frames = bytearray()
    # ventanas de 12 s: 7 s hablando, pausa de 2 s, 'eh' corto y otra frase
    plan = []
    t = 0.0
    while t < seconds:
        plan.append((t, min(seconds, t + 7.0), 1.0))
        plan.append((t + 7.0, min(seconds, t + 9.0), 0.0))
        plan.append((t + 9.0, min(seconds, t + 9.35), 0.22))  # eh
        plan.append((t + 9.7, min(seconds, t + 11.4), 0.8))
        t += 12.0
    for n in range(total):
        t = n / rate
        level = 0.0
        for a, b, amp in plan:
            if a <= t < b:
                level = amp
                break
        if level <= 0:
            sample = 0.0
        else:
            # volumen irregular y timbre de voz sintetica
            wobble = 0.55 + 0.35 * math.sin(2 * math.pi * (0.23 + seed) * t)
            f0 = base * (1 + 0.06 * math.sin(2 * math.pi * 0.7 * t))
            carrier = sum(math.sin(2 * math.pi * f0 * k * t) / k for k in (1, 2, 3, 4))
            sample = level * wobble * 0.28 * carrier * (0.6 + 0.4 * math.sin(2 * math.pi * 3.1 * t))
        v = int(max(-1.0, min(1.0, sample)) * 32767)
        frames += struct.pack("<h", v)
    with wave.open(str(path), "wb") as out:
        out.setnchannels(1); out.setsampwidth(2); out.setframerate(rate); out.writeframes(bytes(frames))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="/tmp/agntia-test-media")
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    ffmpeg("-version")
    face_a, face_b = out / "face_a.ppm", out / "face_b.ppm"
    ppm(face_a, W, H)
    ppm(face_b, W, H)
    prod = out / "producto.ppm"
    product_ppm(prod, 720, 405, (245, 244, 240))

    # 1. Hablando a camara, vertical, 72 s, luz floja y volumen irregular.
    talk_audio = out / "voz_hablando.wav"
    wav_voice(talk_audio, 72, 165)
    ffmpeg("-loop", "1", "-framerate", "20", "-i", str(face_a), "-i", str(talk_audio),
           "-vf", "scale=540:960,eq=brightness=-0.14:contrast=0.85:saturation=0.9",
           "-c:v", "libx264", "-preset", "ultrafast", "-crf", "30", "-pix_fmt", "yuv420p",
           "-c:a", "aac", "-b:a", "96k", "-t", "72", "-shortest", str(out / "1-hablando-vertical.mp4"))

    # 2. Entrevista o charla, horizontal, 300 s, dos voces y varios temas.
    a_audio, b_audio = out / "voz_a.wav", out / "voz_b.wav"
    wav_voice(a_audio, 150, 150)
    wav_voice(b_audio, 150, 215, 0.4)
    ffmpeg("-i", str(a_audio), "-i", str(b_audio),
           "-filter_complex", "[0:a][1:a]concat=n=2:v=0:a=1[a]", "-map", "[a]", str(out / "charla.wav"))
    ffmpeg("-loop", "1", "-framerate", "10", "-i", str(face_a), "-loop", "1", "-framerate", "10", "-i", str(face_b),
           "-i", str(out / "charla.wav"),
           "-filter_complex",
           "[0:v]scale=480:270[a];[1:v]scale=480:270[b];"
           "[a][b]hstack=inputs=2:shortest=1,scale=640:360[v]",
           "-map", "[v]", "-map", "2:a", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "32", "-pix_fmt", "yuv420p",
           "-c:a", "aac", "-b:a", "96k", "-t", "300", "-shortest", str(out / "2-entrevista-horizontal.mp4"))

    # 3. Producto: tres tomas cortas sin voz y dos fotos.
    for index, seconds in enumerate((8, 7, 6), start=1):
        ffmpeg("-loop", "1", "-framerate", "25", "-i", str(prod),
               "-vf", f"scale=640:360,zoompan=z='1+0.04*sin(2*PI*on/{seconds * 25})':d=1:s=640x360:fps=25",
               "-c:v", "libx264", "-preset", "ultrafast", "-crf", "28", "-pix_fmt", "yuv420p",
               "-an", "-t", str(seconds), str(out / f"3-producto-toma-{index}.mp4"))
    for index, bg in enumerate(((236, 228, 215), (220, 232, 238)), start=1):
        pic = out / f"foto-{index}.ppm"
        product_ppm(pic, 720, 720, bg)
        ffmpeg("-i", str(pic), str(out / f"3-producto-foto-{index}.png"))
    print(f"Listo. Material en {out}. No se ha subido nada.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
