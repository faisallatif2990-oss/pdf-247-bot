"""File conversion, OCR image->text, and image compression.

Real implementations only. Errors raise ConvError with a user-friendly
message the bot can send straight to the user.
"""
import os
import shutil
import subprocess

from PIL import Image

try:
    import pillow_heif
    pillow_heif.register_heif_opener()
    HEIF_OK = True
except Exception:
    HEIF_OK = False

from pdfops import PdfError as ConvError  # same user-facing error type

MAX_UPLOAD_MB = 50


def _check_upload_size(path):
    if os.path.getsize(path) / (1024 * 1024) > MAX_UPLOAD_MB:
        raise ConvError(
            f"Result is {os.path.getsize(path) / (1024 * 1024):.1f} MB — Telegram bots can only "
            f"send files up to {MAX_UPLOAD_MB} MB. Try a smaller file."
        )


IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tiff", ".tif", ".heic", ".heif", ".gif"}
AUDIO_EXTS = {".mp3", ".wav", ".ogg", ".m4a", ".flac", ".aac"}
VIDEO_EXTS = {".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v"}


def detect_kind(path):
    ext = os.path.splitext(path)[1].lower()
    if ext in IMAGE_EXTS:
        return "image"
    if ext in AUDIO_EXTS:
        return "audio"
    if ext in VIDEO_EXTS:
        return "video"
    return "other"


def convert_image(in_path, out_path, fmt):
    """Convert an image to JPG / PNG / WebP. fmt: 'jpg', 'png', 'webp'."""
    fmt = fmt.lower()
    if fmt not in ("jpg", "png", "webp"):
        raise ConvError("Image conversion supports JPG, PNG and WebP only.")
    ext = os.path.splitext(in_path)[1].lower()
    if ext in (".heic", ".heif") and not HEIF_OK:
        raise ConvError("HEIC support is not installed on this server. Send JPG/PNG/WebP instead.")
    try:
        img = Image.open(in_path)
    except Exception:
        raise ConvError("Could not read this image. Send a JPG, PNG, WebP, BMP, TIFF or HEIC image.")
    if img.mode in ("RGBA", "LA", "P") and fmt == "jpg":
        bg = Image.new("RGB", img.size, (255, 255, 255))
        bg.paste(img, mask=img.split()[-1] if img.mode in ("RGBA", "LA") else None)
        img = bg
    elif img.mode != "RGB":
        img = img.convert("RGB")
    save_kw = {"jpg": {"format": "JPEG", "quality": 92},
               "png": {"format": "PNG"},
               "webp": {"format": "WEBP", "quality": 90}}[fmt]
    img.save(out_path, **save_kw)
    _check_upload_size(out_path)
    return out_path


def convert_media(in_path, out_path, target):
    """Video->MP3, audio->MP3/WAV, video->MP4. Uses ffmpeg. target: 'mp3', 'wav', 'mp4'."""
    if shutil.which("ffmpeg") is None:
        raise ConvError("Media conversion is not installed on this server. Please try again later.")
    kind = detect_kind(in_path)
    if target == "mp3":
        if kind not in ("video", "audio"):
            raise ConvError("MP3 conversion needs a video or audio file.")
        cmd = ["ffmpeg", "-y", "-i", in_path, "-vn", "-codec:a", "libmp3lame", "-q:a", "4", out_path]
    elif target == "wav":
        if kind != "audio":
            raise ConvError("WAV conversion needs an audio file.")
        cmd = ["ffmpeg", "-y", "-i", in_path, out_path]
    elif target == "mp4":
        if kind != "video":
            raise ConvError("MP4 conversion needs a video file.")
        cmd = ["ffmpeg", "-y", "-i", in_path, "-codec:v", "libx264", "-preset", "fast",
               "-codec:a", "aac", out_path]
    else:
        raise ConvError(f"Unsupported conversion target: {target}")
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    if r.returncode != 0 or not os.path.exists(out_path) or os.path.getsize(out_path) == 0:
        raise ConvError("Conversion failed. The file may be corrupt or in an unsupported codec.")
    _check_upload_size(out_path)
    return out_path


# ---------------------------------------------------------------- OCR image -> text
def ocr_image(in_path, out_path):
    """Tesseract OCR on an image -> .txt file. Returns (txt_path, text)."""
    if shutil.which("tesseract") is None:
        raise ConvError("OCR is not installed on this server. Please try again later.")
    ext = os.path.splitext(in_path)[1].lower()
    if ext in (".heic", ".heif") and not HEIF_OK:
        raise ConvError("HEIC support is not installed on this server. Send JPG/PNG/WebP instead.")
    # Tesseract reads images directly; normalise via Pillow for odd formats
    try:
        img = Image.open(in_path)
        if img.mode not in ("RGB", "L"):
            img = img.convert("RGB")
        norm = os.path.splitext(in_path)[0] + "_norm.png"
        img.save(norm, "PNG")
    except Exception:
        raise ConvError("Could not read this image. Send a JPG, PNG, WebP, BMP or TIFF image.")
    # Tesseract's default page segmentation (PSM 3) expects document
    # pages and finds nothing on graphics/logos with big clear text
    # (e.g. the bot's own mascot: PSM 3 returns empty, PSM 6/11 read
    # "PDF"). Retry with sparse-text modes before giving up, so a photo
    # of a sign or logo works as well as a page of text.
    text = ""
    saw_error = False
    for psm in ("3", "6", "11"):
        r = subprocess.run(["tesseract", norm, "stdout", "--psm", psm],
                           capture_output=True, text=True, timeout=300)
        if r.returncode != 0:
            saw_error = True
            continue
        text = r.stdout.strip()
        if text:
            break
    os.path.exists(norm) and os.remove(norm)
    if not text:
        if saw_error:
            raise ConvError("OCR failed on this image. Try a clearer photo with good lighting.")
        raise ConvError("No text found in this image. Make sure the photo is clear and contains readable text.")
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(text + "\n")
    _check_upload_size(out_path)
    return out_path, text


# ---------------------------------------------------------------- Image compress / resize
def compress_image(in_path, out_path, quality="medium", max_dim=0):
    """Compress and optionally resize an image. quality: high/medium/low.
    max_dim: 0 = keep size, else max width/height in px."""
    q = {"high": 85, "medium": 70, "low": 50}.get(quality, 70)
    ext = os.path.splitext(in_path)[1].lower()
    if ext in (".heic", ".heif") and not HEIF_OK:
        raise ConvError("HEIC support is not installed on this server. Send JPG/PNG/WebP instead.")
    try:
        img = Image.open(in_path)
    except Exception:
        raise ConvError("Could not read this image. Send a JPG, PNG, WebP, BMP or TIFF image.")
    if max_dim and max(img.size) > max_dim:
        img.thumbnail((max_dim, max_dim), Image.LANCZOS)
    if img.mode in ("RGBA", "LA", "P"):
        img = img.convert("RGB")
    img.save(out_path, "JPEG", quality=q, optimize=True)
    _check_upload_size(out_path)
    return out_path
