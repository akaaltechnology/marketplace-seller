#!/usr/bin/env python3
"""Get photos ready to post or edit: upright JPEG copies with location and camera data removed.

  python3 photos.py OUT_FOLDER photo1.jpg photo2.HEIC ...
Needs Pillow (and pillow-heif for HEIC): pip install pillow pillow-heif. Originals are never changed.
"""
import sys
from pathlib import Path

def main():
    if len(sys.argv) < 3: sys.exit(__doc__)
    try: from PIL import Image, ImageOps
    except ImportError: sys.exit("STOPPED  Pillow is missing: pip install pillow pillow-heif")
    try:
        import pillow_heif; pillow_heif.register_heif_opener()
    except ImportError: pass
    out = Path(sys.argv[1]).expanduser(); out.mkdir(parents=True, exist_ok=True); bad = 0
    for i, name in enumerate(sys.argv[2:], 1):
        src = Path(name).expanduser(); dest = out / f"photo-{i}.jpg"
        if dest.exists(): bad += 1; print(f"SKIPPED {dest} already exists"); continue
        try:
            im = ImageOps.exif_transpose(Image.open(src)); gps = bool(im.getexif().get_ifd(0x8825))
            im = im.convert("RGB"); im.thumbnail((2048, 2048))
            clean = Image.new("RGB", im.size); clean.paste(im); clean.save(dest, "JPEG", quality=90)
        except Exception as e:
            bad += 1; print(f"FAILED  {src.name}: {e}" + (" (HEIC needs pillow-heif)" if src.suffix.lower() in (".heic", ".heif") else "")); continue
        small = "  small: retake closer" if max(clean.size) < 900 else ""
        print(f"READY   {dest}  {clean.width}x{clean.height}{'  location data removed' if gps else ''}{small}")
    sys.exit(1 if bad else 0)

if __name__ == "__main__": main()
