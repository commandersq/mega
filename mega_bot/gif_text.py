from __future__ import annotations

import asyncio
import io
import os
import tempfile
from pathlib import Path
from urllib.parse import quote

import aiohttp
from PIL import Image, ImageDraw, ImageFont, ImageOps

MAX_INPUT_BYTES = 20 * 1024 * 1024
MAX_OUTPUT_BYTES = 5 * 1024 * 1024
MAX_VIDEO_SECONDS = 15
FONT_URL = (
    "https://raw.githubusercontent.com/google/fonts/main/ofl/vazirmatn/"
    "Vazirmatn%5Bwght%5D.ttf"
)
_FONT_PATH = Path(tempfile.gettempdir()) / "mega-vazirmatn.ttf"


async def _get_font_path() -> str | None:
    if _FONT_PATH.exists() and _FONT_PATH.stat().st_size > 20_000:
        return str(_FONT_PATH)

    timeout = aiohttp.ClientTimeout(total=20, connect=8)
    try:
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.get(FONT_URL) as response:
                if response.status == 200:
                    data = await response.read()
                    if len(data) > 20_000:
                        _FONT_PATH.write_bytes(data)
                        return str(_FONT_PATH)
    except Exception:
        pass

    for candidate in (
        "/usr/share/fonts/truetype/vazirmatn/Vazirmatn-Bold.ttf",
        "/usr/share/fonts/truetype/noto/NotoSansArabic-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    ):
        if Path(candidate).exists():
            return candidate
    return None


def _shape_text(text: str) -> str:
    try:
        import arabic_reshaper
        from bidi.algorithm import get_display
        return get_display(arabic_reshaper.reshape(text))
    except Exception:
        return text


def _wrap_line(draw: ImageDraw.ImageDraw, text: str, font, max_width: int) -> list[str]:
    words = text.split()
    if not words:
        return [""]
    lines: list[str] = []
    current = ""
    for word in words:
        trial = f"{current} {word}".strip()
        shaped = _shape_text(trial)
        if draw.textbbox((0, 0), shaped, font=font, stroke_width=2)[2] <= max_width:
            current = trial
            continue
        if current:
            lines.append(current)
            current = ""
        # Split an exceptionally long word without allowing it outside the frame.
        chunk = ""
        for char in word:
            trial_chunk = chunk + char
            shaped_chunk = _shape_text(trial_chunk)
            if chunk and draw.textbbox((0, 0), shaped_chunk, font=font, stroke_width=2)[2] > max_width:
                lines.append(chunk)
                chunk = char
            else:
                chunk = trial_chunk
        current = chunk
    if current:
        lines.append(current)
    return lines or [""]


def _make_overlay(text: str, width: int, height: int, font_path: str | None) -> Image.Image:
    text = " ".join((text or "").split())[:500]
    if not font_path:
        raise ValueError("فونت فارسی در دسترس نیست؛ کمی بعد دوباره امتحان کن.")
    overlay = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    margin_x = max(8, int(width * 0.045))
    margin_bottom = max(8, int(height * 0.055))
    max_width = max(20, width - margin_x * 2)
    max_height = max(18, int(height * 0.34))
    start_size = max(12, min(72, int(height * 0.12)))
    selected = None

    for size in range(start_size, 7, -1):
        try:
            font = ImageFont.truetype(font_path, size)
        except Exception:
            font = ImageFont.load_default()
        stroke = max(1, size // 13)
        lines = _wrap_line(draw, text, font, max_width)
        shaped_lines = [_shape_text(line) for line in lines]
        boxes = [
            draw.textbbox((0, 0), line, font=font, stroke_width=stroke)
            for line in shaped_lines
        ]
        line_heights = [max(1, box[3] - box[1]) for box in boxes]
        gap = max(2, size // 5)
        block_height = sum(line_heights) + gap * max(0, len(lines) - 1)
        max_line_width = max((box[2] - box[0] for box in boxes), default=0)
        if block_height <= max_height and max_line_width <= max_width:
            selected = (font, stroke, shaped_lines, boxes, line_heights, gap, block_height)
            break

    if selected is None:
        font = ImageFont.truetype(font_path, 8)
        stroke = 1
        original_text = text
        shaped = _shape_text(text)
        while shaped and draw.textbbox((0, 0), shaped + "…", font=font, stroke_width=stroke)[2] > max_width:
            text = text[:-1]
            shaped = _shape_text(text.rstrip())
        if len(text) < len(original_text):
            shaped = shaped.rstrip() + "…"
        box = draw.textbbox((0, 0), shaped, font=font, stroke_width=stroke)
        selected = (font, stroke, [shaped], [box], [max(1, box[3] - box[1])], 2, max(1, box[3] - box[1]))

    font, stroke, lines, boxes, heights, gap, block_height = selected
    y = max(2, height - margin_bottom - block_height)
    for line, box, line_height in zip(lines, boxes, heights):
        line_width = max(0, box[2] - box[0])
        x = (width - line_width) // 2 - box[0]
        x = max(margin_x - box[0], min(width - margin_x - line_width - box[0], x))
        y_pos = max(0, min(height - line_height, y - box[1]))
        draw.text(
            (x, y_pos),
            line,
            font=font,
            fill=(255, 255, 255, 255),
            stroke_width=stroke,
            stroke_fill=(0, 0, 0, 245),
        )
        y += line_height + gap
    return overlay


def make_photo_with_text(raw: bytes, text: str, font_path: str | None) -> bytes:
    with Image.open(io.BytesIO(raw)) as source:
        image = ImageOps.exif_transpose(source).convert("RGBA")
        if image.width > 1800 or image.height > 1800:
            image.thumbnail((1800, 1800), Image.Resampling.LANCZOS)
        overlay = _make_overlay(text, image.width, image.height, font_path)
        result = Image.alpha_composite(image, overlay).convert("RGB")
        output = io.BytesIO()
        result.save(output, format="JPEG", quality=92, optimize=True)
        return output.getvalue()


async def download_media(client, file_id: str) -> tuple[bytes, str]:
    file_info = await client.get_file(file_id)
    file_path = getattr(file_info, "file_path", None)
    if not file_path:
        raise ValueError("مسیر فایل از سرور بله دریافت نشد.")

    host = client.base_url.split("/bot", 1)[0].rstrip("/")
    url = f"{host}/file/bot{client.token}/{quote(file_path, safe='/')}"
    timeout = aiohttp.ClientTimeout(total=60, connect=15)
    chunks = []
    total = 0
    async with aiohttp.ClientSession(timeout=timeout) as session:
        async with session.get(url) as response:
            if response.status != 200:
                raise ValueError(f"دانلود فایل ناموفق بود (HTTP {response.status}).")
            async for chunk in response.content.iter_chunked(64 * 1024):
                total += len(chunk)
                if total > MAX_INPUT_BYTES:
                    raise ValueError("حجم فایل بیشتر از ۲۰ مگابایت است.")
                chunks.append(chunk)
    return b"".join(chunks), Path(file_path).name or "media.bin"


async def _run_ffmpeg(args: list[str], timeout: int = 120) -> None:
    import imageio_ffmpeg

    executable = imageio_ffmpeg.get_ffmpeg_exe()
    process = await asyncio.create_subprocess_exec(
        executable,
        *args,
        stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        _, stderr = await asyncio.wait_for(process.communicate(), timeout=timeout)
    except asyncio.TimeoutError:
        process.kill()
        await process.wait()
        raise ValueError("پردازش فایل بیش از حد طول کشید؛ یک فایل کوتاه‌تر امتحان کن.")
    if process.returncode != 0:
        details = (stderr or b"").decode("utf-8", "ignore")[-1200:]
        raise ValueError(f"فرمت فایل قابل پردازش نیست: {details}")


async def make_animation_with_text(
    raw: bytes, filename: str, text: str, font_path: str | None
) -> bytes:
    suffix = Path(filename or "").suffix.lower()
    if suffix not in (".gif", ".mp4", ".mov", ".webm", ".m4v", ".mkv"):
        suffix = ".mp4"

    with tempfile.TemporaryDirectory(prefix="mega-gif-text-") as temp_dir:
        root = Path(temp_dir)
        input_path = root / f"input{suffix}"
        preview_path = root / "preview.png"
        overlay_path = root / "overlay.png"
        output_path = root / "output.gif"
        input_path.write_bytes(raw)

        scale_filter = "scale=w='min(480,iw)':h='min(480,ih)':force_original_aspect_ratio=decrease:flags=lanczos"
        await _run_ffmpeg([
            "-y", "-i", str(input_path), "-vf", scale_filter,
            "-frames:v", "1", str(preview_path),
        ])
        with Image.open(preview_path) as preview:
            width, height = preview.size
        overlay = _make_overlay(text, width, height, font_path)
        overlay.save(overlay_path, format="PNG")

        filter_graph = (
            f"[0:v]fps=12,{scale_filter}[base];"
            "[base][1:v]overlay=0:0:shortest=1,split[a][b];"
            "[a]palettegen=max_colors=128:stats_mode=diff[p];"
            "[b][p]paletteuse=dither=bayer"
        )
        await _run_ffmpeg([
            "-y",
            "-i", str(input_path),
            "-loop", "1", "-i", str(overlay_path),
            "-filter_complex", filter_graph,
            "-t", str(MAX_VIDEO_SECONDS),
            "-an",
            "-loop", "0",
            "-f", "gif",
            str(output_path),
        ])
        data = output_path.read_bytes()
        if len(data) > MAX_OUTPUT_BYTES:
            raise ValueError("حجم خروجی بیشتر از ۵ مگابایت شد؛ یک ویدئوی کوتاه‌تر یا کم‌حجم‌تر بفرست.")
        return data


async def get_font_path() -> str | None:
    return await _get_font_path()
