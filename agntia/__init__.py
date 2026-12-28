"""Agntia-video."""
import base64
import tempfile
from pathlib import Path


def _ensure_emoji_font() -> None:
    """Recupera NotoEmoji.ttf desde sus cuatro partes base64 si falta el binario."""
    fonts = Path(__file__).parent / "resources" / "fonts"
    target = fonts / "NotoEmoji.ttf"
    if target.is_file():
        return
    parts = [fonts / f"NotoEmoji.font.b64.{n}" for n in (1, 2, 3, 4)]
    if not all(part.is_file() for part in parts):
        return
    try:
        data = base64.b64decode("".join(part.read_text(encoding="ascii").strip() for part in parts), validate=True)
    except Exception:
        return
    for dest in (target, Path(tempfile.gettempdir()) / "agntia-NotoEmoji.ttf"):
        try:
            temp = dest.with_suffix(".tmp")
            temp.write_bytes(data)
            temp.replace(dest)
            if dest == target:
                return
        except OSError:
            continue


_ensure_emoji_font()
