#!/usr/bin/env python3
"""Convert a still or animated image into a small looping GIF using Pillow."""
from __future__ import annotations
import sys
from pathlib import Path
from PIL import Image, ImageOps, ImageSequence

try:
    import pillow_heif
    pillow_heif.register_heif_opener()
except Exception:
    pass
try:
    import pillow_avif
except Exception:
    pass

MAX_EDGE = 360
MAX_FRAMES = 120
MAX_DURATION_MS = 10_000

def palette_frame(source: Image.Image) -> Image.Image:
    frame = ImageOps.exif_transpose(source).convert("RGBA")
    frame.thumbnail((MAX_EDGE, MAX_EDGE), Image.Resampling.LANCZOS)
    alpha = frame.getchannel("A")
    background = Image.new("RGB", frame.size, (255, 255, 255))
    background.paste(frame.convert("RGB"), mask=alpha)
    result = background.quantize(colors=255, method=Image.Quantize.MEDIANCUT)
    transparent = alpha.point(lambda value: 255 if value < 128 else 0)
    result.paste(255, mask=transparent)
    result.info["transparency"] = 255
    return result

def convert(source: Path, destination: Path) -> None:
    if not source.is_file() or source.stat().st_size == 0:
        raise ValueError("input file is missing or empty")
    frames: list[Image.Image] = []
    durations: list[int] = []
    elapsed = 0
    with Image.open(source) as image:
        total_frames = int(getattr(image, "n_frames", 1) or 1)
        if total_frames <= 1:
            frames.append(palette_frame(image))
            durations.append(2000)
        else:
            for index, frame in enumerate(ImageSequence.Iterator(image)):
                if index >= MAX_FRAMES or elapsed >= MAX_DURATION_MS:
                    break
                duration = max(20, min(1000, int(frame.info.get("duration", image.info.get("duration", 100)) or 100)))
                duration = min(duration, MAX_DURATION_MS - elapsed)
                frames.append(palette_frame(frame.copy()))
                durations.append(duration)
                elapsed += duration
            if not frames:
                raise ValueError("animated image contains no readable frames")
    destination.parent.mkdir(parents=True, exist_ok=True)
    frames[0].save(destination, format="GIF", save_all=True, append_images=frames[1:],
                   duration=durations, loop=0, disposal=2, optimize=True, transparency=255)
    if not destination.is_file() or destination.stat().st_size == 0:
        raise ValueError("Pillow produced an empty GIF")

if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit("usage: image_to_gif.py INPUT OUTPUT")
    try:
        convert(Path(sys.argv[1]), Path(sys.argv[2]))
    except Exception as exc:
        print(f"image_to_gif failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        raise SystemExit(2)
