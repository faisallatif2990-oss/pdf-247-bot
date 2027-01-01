"""PDF operations for the Telegram documents bot.

Every function is real: it takes real files and returns a real output file
(or a list of output files). Errors raise PdfError with a user-friendly
message that the bot can send straight to the user.
"""
import os
import re
import shutil
import subprocess
import sys
import zipfile

import pymupdf  # PyMuPDF
from pypdf import PdfReader, PdfWriter

MAX_DOWNLOAD_MB = 20
MAX_UPLOAD_MB = 50


class PdfError(Exception):
    """User-facing error: message is safe to send to the user."""


def _check_pdf(path):
    if not os.path.exists(path):
        raise PdfError("File not found on the server. Please send it again.")
    try:
        r = PdfReader(path)
        if r.is_encrypted:
            raise PdfError("This PDF is password-protected. Unlock it first (Lock / Unlock PDF).")
        if len(r.pages) == 0:
            raise PdfError("This PDF has no pages.")
    except PdfError:
        raise
    except Exception:
        raise PdfError("That file is not a valid PDF (or it is corrupt). Please send a working PDF file.")


def _size_mb(path):
    return os.path.getsize(path) / (1024 * 1024)


def _check_upload_size(path):
    if _size_mb(path) > MAX_UPLOAD_MB:
        raise PdfError(
            f"Result is {_size_mb(path):.1f} MB — Telegram bots can only send files up to "
            f"{MAX_UPLOAD_MB} MB. Try a stronger compression level or a smaller file."
        )


# ---------------------------------------------------------------- 1. Images -> PDF
def images_to_pdf(image_paths, out_path, page_size="a4", quality="high"):
    """Batch of images -> one PDF. page_size: 'a4' or 'photo'. quality: high/medium/low."""
    if not image_paths:
        raise PdfError("No images received. Please send at least one image.")
    q = {"high": 95, "medium": 80, "low": 60}.get(quality, 95)
    doc = pymupdf.open()
    a4 = pymupdf.Rect(0, 0, 595, 842)  # A4 in points
    for p in image_paths:
        # Pillow reads every format we accept (JPG/PNG/WebP/BMP/TIFF/HEIC/GIF)
        from PIL import Image
        import io
        try:
            img = Image.open(p).convert("RGB")
        except Exception:
            raise PdfError(f"Could not read image {os.path.basename(p)}. Send JPG, PNG, WebP, BMP or TIFF images.")
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=q)
        buf.seek(0)
        if page_size == "a4":
            page = doc.new_page(width=595, height=842)
            # fit image inside A4 with a small margin, keeping aspect ratio
            iw, ih = img.size
            scale = min((595 - 36) / iw, (842 - 36) / ih)
            w, h = iw * scale, ih * scale
            rect = pymupdf.Rect((595 - w) / 2, (842 - h) / 2, (595 + w) / 2, (842 + h) / 2)
            page.insert_image(rect, stream=buf.getvalue())
        else:  # photo size: page = image size at 72 dpi, capped
            iw, ih = img.size
            scale = 1.0
            if max(iw, ih) > 2000:
                scale = 2000 / max(iw, ih)
            w, h = iw * scale, ih * scale
            page = doc.new_page(width=w, height=h)
            page.insert_image(pymupdf.Rect(0, 0, w, h), stream=buf.getvalue())
    doc.save(out_path, garbage=4, deflate=True)
    doc.close()
    _check_upload_size(out_path)
    return out_path


# ---------------------------------------------------------------- 2. Merge PDFs
def merge_pdfs(pdf_paths, out_path):
    if len(pdf_paths) < 2:
        raise PdfError("Send at least 2 PDFs to merge.")
    for p in pdf_paths:
        _check_pdf(p)
    writer = PdfWriter()
    for p in pdf_paths:
        writer.append(p)
    with open(out_path, "wb") as f:
        writer.write(f)
    _check_upload_size(out_path)
    return out_path


# ---------------------------------------------------------------- 3. Split / extract pages
def _parse_ranges(spec, total):
    """'1-3,5' -> sorted list of 0-based page indexes. Raises PdfError on bad input."""
    pages = set()
    for part in spec.replace(" ", "").split(","):
        if not part:
            continue
        if "-" in part:
            a, b = part.split("-", 1)
            try:
                a, b = int(a), int(b)
            except ValueError:
                raise PdfError(f"'{part}' is not a valid page range. Use e.g. 1-3,5")
            if a < 1 or b > total or a > b:
                raise PdfError(f"Pages {a}-{b} are outside this PDF (it has {total} pages).")
            pages.update(range(a - 1, b))
        else:
            try:
                n = int(part)
            except ValueError:
                raise PdfError(f"'{part}' is not a page number. Use e.g. 1-3,5")
            if n < 1 or n > total:
                raise PdfError(f"Page {n} does not exist — this PDF has {total} pages.")
            pages.add(n - 1)
    if not pages:
        raise PdfError("No pages selected. Send a range like 1-3,5")
    return sorted(pages)


def split_pdf(pdf_path, ranges_spec, out_path):
    _check_pdf(pdf_path)
    reader = PdfReader(pdf_path)
    pages = _parse_ranges(ranges_spec, len(reader.pages))
    writer = PdfWriter()
    for i in pages:
        writer.add_page(reader.pages[i])
    with open(out_path, "wb") as f:
        writer.write(f)
    _check_upload_size(out_path)
    return out_path


# ---------------------------------------------------------------- 4. Compress PDF (Ghostscript)
GS_PRESETS = {
    "high": "/printer",    # high quality, modest shrink
    "medium": "/ebook",    # balanced
    "small": "/screen",    # smallest file
}


def compress_pdf(pdf_path, out_path, level="medium"):
    _check_pdf(pdf_path)
    preset = GS_PRESETS.get(level, "/ebook")
    cmd = [
        "gs", "-sDEVICE=pdfwrite", "-dCompatibilityLevel=1.4",
        f"-dPDFSETTINGS={preset}", "-dNOPAUSE", "-dQUIET", "-dBATCH",
        f"-sOutputFile={out_path}", pdf_path,
    ]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    if r.returncode != 0 or not os.path.exists(out_path) or os.path.getsize(out_path) == 0:
        raise PdfError("Ghostscript could not compress this PDF. It may be corrupt or already minimal.")
    # Ghostscript can make tiny/already-optimised PDFs BIGGER. Never hand the user a larger file.
    if os.path.getsize(out_path) >= os.path.getsize(pdf_path):
        shutil.copyfile(pdf_path, out_path)
    _check_upload_size(out_path)
    return out_path


# ---------------------------------------------------------------- 5. Rotate / crop / scale
def rotate_pdf(pdf_path, out_path, angle):
    _check_pdf(pdf_path)
    if angle not in (90, 180, 270):
        raise PdfError("Rotation must be 90, 180 or 270 degrees.")
    reader = PdfReader(pdf_path)
    writer = PdfWriter()
    for page in reader.pages:
        page.rotate(angle)
        writer.add_page(page)
    with open(out_path, "wb") as f:
        writer.write(f)
    _check_upload_size(out_path)
    return out_path


def crop_pdf(pdf_path, out_path, margin_pct):
    """Crop margin_pct percent off every side of every page."""
    _check_pdf(pdf_path)
    if not (0 < margin_pct < 45):
        raise PdfError("Crop margin must be between 1 and 44 percent.")
    doc = pymupdf.open(pdf_path)
    for page in doc:
        r = page.rect
        mx, my = r.width * margin_pct / 100, r.height * margin_pct / 100
        page.set_cropbox(pymupdf.Rect(r.x0 + mx, r.y0 + my, r.x1 - mx, r.y1 - my))
    doc.save(out_path, garbage=4, deflate=True)
    doc.close()
    _check_upload_size(out_path)
    return out_path


def scale_pdf(pdf_path, out_path, pct):
    """Scale every page to pct percent of its size."""
    _check_pdf(pdf_path)
    if pct not in (50, 75, 125, 150, 200):
        raise PdfError("Scale must be 50, 75, 125, 150 or 200 percent.")
    factor = pct / 100.0
    src = pymupdf.open(pdf_path)
    out = pymupdf.open()
    for page in src:
        r = page.rect
        new = out.new_page(width=r.width * factor, height=r.height * factor)
        new.show_pdf_page(pymupdf.Rect(0, 0, r.width * factor, r.height * factor), src, page.number)
    out.save(out_path, garbage=4, deflate=True)
    src.close()
    out.close()
    _check_upload_size(out_path)
    return out_path


# ---------------------------------------------------------------- 6. Watermark + page numbers
def watermark_pdf(pdf_path, out_path, text, add_numbers=True):
    _check_pdf(pdf_path)
    if not text or len(text) > 60:
        raise PdfError("Watermark text must be 1-60 characters.")
    doc = pymupdf.open(pdf_path)
    total = len(doc)
    for i, page in enumerate(doc):
        r = page.rect
        # diagonal watermark, light grey, rotated 45 deg around the page centre
        cx, cy = r.width / 2, r.height / 2
        tlen = pymupdf.get_text_length(text, fontname="helv", fontsize=48)
        page.insert_text(
            pymupdf.Point(cx - tlen / 2, cy), text, fontsize=48, fontname="helv",
            color=(0.8, 0.8, 0.8),
            morph=(pymupdf.Point(cx, cy), pymupdf.Matrix(45)),
            overlay=True,
        )
        if add_numbers:
            page.insert_textbox(
                pymupdf.Rect(r.x0, r.y1 - 30, r.x1, r.y1 - 10),
                f"{i + 1} / {total}", fontsize=10, fontname="helv",
                color=(0.4, 0.4, 0.4), align=1, overlay=True,
            )
    doc.save(out_path, garbage=4, deflate=True)
    doc.close()
    _check_upload_size(out_path)
    return out_path


# ---------------------------------------------------------------- 7. Encrypt / decrypt
def encrypt_pdf(pdf_path, out_path, password):
    _check_pdf(pdf_path)
    if not password or len(password) < 4:
        raise PdfError("Password must be at least 4 characters.")
    reader = PdfReader(pdf_path)
    writer = PdfWriter()
    for page in reader.pages:
        writer.add_page(page)
    writer.encrypt(password)
    with open(out_path, "wb") as f:
        writer.write(f)
    _check_upload_size(out_path)
    return out_path


def decrypt_pdf(pdf_path, out_path, password):
    if not os.path.exists(pdf_path):
        raise PdfError("File not found on the server. Please send it again.")
    reader = PdfReader(pdf_path)
    if not reader.is_encrypted:
        raise PdfError("This PDF is not locked — nothing to unlock.")
    if reader.decrypt(password) == 0:
        raise PdfError("Wrong password. Please try again with the correct password.")
    writer = PdfWriter()
    for page in reader.pages:
        writer.add_page(page)
    with open(out_path, "wb") as f:
        writer.write(f)
    _check_upload_size(out_path)
    return out_path


# ---------------------------------------------------------------- 8. PDF -> images / extract text / images
def pdf_to_images(pdf_path, out_dir, dpi=150):
    _check_pdf(pdf_path)
    os.makedirs(out_dir, exist_ok=True)
    doc = pymupdf.open(pdf_path)
    paths = []
    for i, page in enumerate(doc):
        pix = page.get_pixmap(dpi=dpi)
        p = os.path.join(out_dir, f"page-{i + 1}.png")
        pix.save(p)
        paths.append(p)
    doc.close()
    return paths


def extract_text(pdf_path, out_path):
    _check_pdf(pdf_path)
    doc = pymupdf.open(pdf_path)
    parts = []
    for i, page in enumerate(doc):
        parts.append(f"----- Page {i + 1} -----\n{page.get_text()}")
    doc.close()
    text = "\n\n".join(parts).strip()
    if not text:
        raise PdfError("No text found in this PDF. It may be a scanned image — use OCR instead (menu item 12).")
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(text + "\n")
    _check_upload_size(out_path)
    return out_path


def extract_images(pdf_path, out_dir):
    _check_pdf(pdf_path)
    os.makedirs(out_dir, exist_ok=True)
    doc = pymupdf.open(pdf_path)
    paths = []
    n = 0
    for pno, page in enumerate(doc):
        for img in page.get_images(full=True):
            xref = img[0]
            try:
                pix = pymupdf.Pixmap(doc, xref)
            except Exception:
                continue
            if pix.n > 4:
                pix = pymupdf.Pixmap(pymupdf.csRGB, pix)
            n += 1
            p = os.path.join(out_dir, f"image-{pno + 1}-{n}.png")
            pix.save(p)
            paths.append(p)
    doc.close()
    if not paths:
        raise PdfError("No embedded images found in this PDF.")
    return paths


def zip_files(paths, zip_path):
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
        for p in paths:
            z.write(p, os.path.basename(p))
    _check_upload_size(zip_path)
    return zip_path


# ---------------------------------------------------------------- 9. Text -> PDF / Office -> PDF
def text_to_pdf(text, out_path):
    if not text or not text.strip():
        raise PdfError("Send some text first — an empty message makes an empty PDF.")
    doc = pymupdf.open()
    lines = text.split("\n")
    page = doc.new_page(width=595, height=842)
    y = 56
    for line in lines:
        # wrap long lines at ~85 chars
        while len(line) > 85:
            cut = line.rfind(" ", 0, 85)
            cut = cut if cut > 0 else 85
            page.insert_text((48, y), line[:cut], fontsize=11, fontname="helv")
            y += 16
            line = line[cut:].lstrip()
            if y > 800:
                page = doc.new_page(width=595, height=842)
                y = 56
        page.insert_text((48, y), line, fontsize=11, fontname="helv")
        y += 16
        if y > 800:
            page = doc.new_page(width=595, height=842)
            y = 56
    doc.save(out_path, garbage=4, deflate=True)
    doc.close()
    _check_upload_size(out_path)
    return out_path


def office_to_pdf(in_path, out_dir):
    ext = os.path.splitext(in_path)[1].lower()
    if ext not in (".docx", ".doc", ".xlsx", ".xls", ".pptx", ".ppt", ".odt", ".ods", ".odp"):
        raise PdfError(f"Unsupported Office file: {ext}. Send a Word, Excel or PowerPoint file.")
    os.makedirs(out_dir, exist_ok=True)
    cmd = ["soffice", "--headless", "--convert-to", "pdf", "--outdir", out_dir, in_path]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    base = os.path.splitext(os.path.basename(in_path))[0] + ".pdf"
    out_path = os.path.join(out_dir, base)
    if r.returncode != 0 or not os.path.exists(out_path):
        raise PdfError("LibreOffice could not convert this file. It may be corrupt or an unsupported format.")
    _check_upload_size(out_path)
    return out_path


# ---------------------------------------------------------------- 10. OCR layer / PDF -> Word
def _ocrmypdf_cmd():
    """Locate the ocrmypdf executable (PATH, venv bin, or python -m)."""
    p = shutil.which("ocrmypdf")
    if p:
        return [p]
    venv_bin = os.path.join(os.path.dirname(sys.executable), "ocrmypdf")
    if os.path.exists(venv_bin):
        return [venv_bin]
    return [sys.executable, "-m", "ocrmypdf"]


def ocr_pdf(pdf_path, out_path):
    _check_pdf(pdf_path)
    if shutil.which("tesseract") is None:
        raise PdfError("OCR is not installed on this server. Please try again later.")
    cmd = _ocrmypdf_cmd() + ["--output-type", "pdf", "--optimize", "1", pdf_path, out_path]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    if r.returncode != 0 or not os.path.exists(out_path):
        raise PdfError("OCR failed on this PDF. It may be corrupt, or the pages may be too large.")
    _check_upload_size(out_path)
    return out_path


def pdf_to_word(pdf_path, out_path):
    _check_pdf(pdf_path)
    from pdf2docx import Converter
    cv = Converter(pdf_path)
    try:
        cv.convert(out_path, start=0, end=None)
    except Exception as e:
        raise PdfError(f"Could not convert this PDF to Word: {e}")
    finally:
        cv.close()
    if not os.path.exists(out_path) or os.path.getsize(out_path) == 0:
        raise PdfError("Conversion produced an empty Word file. This PDF may be image-only — use OCR first (menu item 12).")
    _check_upload_size(out_path)
    return out_path
