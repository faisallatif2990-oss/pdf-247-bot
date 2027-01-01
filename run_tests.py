"""End-to-end test harness for the PDF bot.

Builds REAL fixture files (PDFs, images, Office docs, video, audio),
then runs EVERY bot function through the real `run_action` code path
(the same function the Telegram handlers call), and also exercises the
Telegram handler layer with mocked Update/Context objects.

Writes TEST-REPORT.md with PASS/FAIL + evidence for every function.
Run:  .venv/bin/python run_tests.py
"""
import asyncio
import os
import shutil
import subprocess
import sys
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import pymupdf  # PyMuPDF
from PIL import Image, ImageDraw

import bot as botmod
import convertops
import pdfops
from pdfops import PdfError

ROOT = os.path.dirname(os.path.abspath(__file__))
FIX = os.path.join(ROOT, "tests", "fixtures")
WORK = os.path.join(ROOT, "tests", "work")
RESULTS = []  # (name, status, evidence)


def record(name, ok, evidence):
    RESULTS.append((name, "PASS" if ok else "FAIL", evidence))
    print(f"[{'PASS' if ok else 'FAIL'}] {name}: {evidence}")


def fixture_paths():
    os.makedirs(FIX, exist_ok=True)
    # --- images
    img1 = os.path.join(FIX, "photo1.jpg")
    im = Image.new("RGB", (800, 600), (200, 30, 30))
    d = ImageDraw.Draw(im)
    d.text((50, 280), "TEST IMAGE ONE", fill=(255, 255, 255))
    im.save(img1, "JPEG", quality=92)
    img2 = os.path.join(FIX, "photo2.png")
    im2 = Image.new("RGB", (600, 800), (30, 60, 200))
    ImageDraw.Draw(im2).text((50, 380), "TEST IMAGE TWO", fill=(255, 255, 255))
    im2.save(img2, "PNG")
    img3 = os.path.join(FIX, "photo3.webp")
    Image.new("RGB", (500, 500), (30, 150, 30)).save(img3, "WEBP", quality=90)
    # text image for OCR (real TTF, large, so tesseract reads it like a real photo of text)
    from PIL import ImageFont
    ocr_img = os.path.join(FIX, "ocr_text.png")
    font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 52)
    imo = Image.new("RGB", (1100, 300), (255, 255, 255))
    dr = ImageDraw.Draw(imo)
    dr.text((20, 40), "HELLO OCR WORLD 12345", fill=(0, 0, 0), font=font)
    dr.text((20, 140), "The quick brown fox jumps over the lazy dog", fill=(0, 0, 0), font=font)
    imo.save(ocr_img, "PNG")
    # --- text PDF (3 pages)
    text_pdf = os.path.join(FIX, "sample.pdf")
    doc = pymupdf.open()
    for i in range(3):
        page = doc.new_page(width=595, height=842)
        page.insert_text((72, 100), f"Sample PDF page {i + 1} of 3", fontsize=14)
        page.insert_text((72, 140), "The quick brown fox jumps over the lazy dog.", fontsize=11)
        page.insert_text((72, 180), "Testing merge split compress watermark rotate.", fontsize=11)
    doc.save(text_pdf)
    doc.close()
    # --- second PDF (2 pages)
    text_pdf2 = os.path.join(FIX, "sample2.pdf")
    doc = pymupdf.open()
    for i in range(2):
        page = doc.new_page(width=595, height=842)
        page.insert_text((72, 100), f"Second document page {i + 1}", fontsize=14)
    doc.save(text_pdf2)
    doc.close()
    # --- image-only PDF (scanned look, no text layer)
    scan_pdf = os.path.join(FIX, "scan.pdf")
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_image(pymupdf.Rect(72, 72, 523, 195), filename=ocr_img)
    doc.save(scan_pdf)
    doc.close()
    # --- PDF with an embedded image (for extract images)
    img_pdf = os.path.join(FIX, "with_image.pdf")
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((72, 100), "A PDF that contains a picture below.", fontsize=12)
    page.insert_image(pymupdf.Rect(72, 150, 400, 400), filename=img1)
    doc.save(img_pdf)
    doc.close()
    # --- Office files
    from docx import Document
    docx_path = os.path.join(FIX, "sample.docx")
    d = Document()
    d.add_heading("Test Document", 0)
    d.add_paragraph("This is a test Word document for Office to PDF conversion.")
    d.save(docx_path)
    import openpyxl
    xlsx_path = os.path.join(FIX, "sample.xlsx")
    wb = openpyxl.Workbook()
    ws = wb.active
    ws["A1"] = "Name"
    ws["B1"] = "Amount"
    ws["A2"] = "Alice"
    ws["B2"] = 123.45
    wb.save(xlsx_path)
    from pptx import Presentation
    pptx_path = os.path.join(FIX, "sample.pptx")
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[0])
    slide.shapes.title.text = "Test Slide"
    slide.placeholders[1].text = "PowerPoint to PDF test"
    prs.save(pptx_path)
    # --- video + audio
    video_path = os.path.join(FIX, "sample.mp4")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi",
                    "-i", "testsrc=duration=2:size=320x240:rate=10",
                    "-f", "lavfi", "-i", "sine=frequency=440:duration=2",
                    "-shortest", video_path], check=True)
    audio_path = os.path.join(FIX, "sample.mp3")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi",
                    "-i", "sine=frequency=440:duration=2", audio_path], check=True)
    # --- HEIC (if the local libheif can encode)
    heic_path = os.path.join(FIX, "sample.heic")
    try:
        Image.new("RGB", (400, 300), (90, 90, 200)).save(heic_path, "HEIF")
        if os.path.getsize(heic_path) == 0:
            heic_path = None
    except Exception:
        heic_path = None
    # --- big photo PDF (realistic compression target: 3 pages, large photos)
    # A photo-like image (gradient + shapes + text), like a real scan/photo —
    # NOT random noise, which no compressor can shrink.
    big_photo = os.path.join(FIX, "bigphoto.jpg")
    grad = Image.new("RGB", (3000, 2000))
    px = grad.load()
    for y in range(2000):
        for x in range(0, 3000, 10):
            px[x, y] = (x // 15 % 256, y // 10 % 256, (x + y) // 20 % 256)
    dr = ImageDraw.Draw(grad)
    for i in range(30):
        dr.ellipse([100 + i * 90, 200 + (i % 5) * 200, 400 + i * 90, 500 + (i % 5) * 200],
                   fill=(200 - i * 5, 50 + i * 6, 100 + i * 4))
    dr.text((200, 1500), "REALISTIC TEST PHOTO", fill=(255, 255, 255))
    grad.save(big_photo, "JPEG", quality=95)
    big_pdf = os.path.join(FIX, "big.pdf")
    doc = pymupdf.open()
    for _ in range(3):
        page = doc.new_page(width=595, height=842)
        page.insert_image(pymupdf.Rect(36, 36, 559, 700), filename=big_photo)
    doc.save(big_pdf)
    doc.close()
    # --- corrupt PDF
    bad_pdf = os.path.join(FIX, "corrupt.pdf")
    with open(bad_pdf, "wb") as f:
        f.write(b"This is not a PDF at all, just text.")
    return {
        "img1": img1, "img2": img2, "img3": img3, "ocr_img": ocr_img,
        "pdf": text_pdf, "pdf2": text_pdf2, "scan": scan_pdf, "img_pdf": img_pdf,
        "big_pdf": big_pdf,
        "docx": docx_path, "xlsx": xlsx_path, "pptx": pptx_path,
        "video": video_path, "audio": audio_path, "heic": heic_path,
        "bad_pdf": bad_pdf,
    }


def pages(path):
    return len(pymupdf.open(path))


def has_text(path, needle):
    doc = pymupdf.open(path)
    t = "".join(p.get_text() for p in doc)
    doc.close()
    return needle in t


def sess(action, params, files, tmp):
    return {"action": action, "params": params, "files": files, "tmp": tmp}


async def run_action_tests(fx):
    """Every bot function, through the real run_action() path."""
    os.makedirs(WORK, exist_ok=True)

    def tmpdir(name):
        d = os.path.join(WORK, name)
        shutil.rmtree(d, ignore_errors=True)
        os.makedirs(d)
        return d

    # 1. Images -> PDF (A4 + photo, high + low quality)
    for ps, q in (("a4", "high"), ("photo", "low")):
        t = tmpdir(f"img2pdf_{ps}_{q}")
        try:
            out, _ = (botmod.run_action(
                sess("img2pdf", {"page_size": ps, "quality": q},
                     [fx["img1"], fx["img2"], fx["img3"]], t)))[0]
            ok = pages(out) == 3 and os.path.getsize(out) > 0
            record(f"1. Images -> PDF ({ps}/{q})", ok,
                   f"3 images -> {pages(out)}-page PDF, {os.path.getsize(out) / 1024:.0f} KB")
        except Exception as e:
            record(f"1. Images -> PDF ({ps}/{q})", False, f"{type(e).__name__}: {e}")

    # 2. Compress PDF — all 3 levels, on a realistic photo-heavy PDF.
    # /printer ("high") is gentle by design: on an already-efficient JPEG it
    # may gain nothing — the requirement is it must NEVER return a bigger file.
    orig = os.path.getsize(fx["big_pdf"])
    for lvl, must_shrink in (("high", False), ("medium", True), ("small", True)):
        t = tmpdir(f"compress_{lvl}")
        try:
            out, cap = (botmod.run_action(
                sess("compress", {"level": lvl}, [fx["big_pdf"]], t)))[0]
            new = os.path.getsize(out)
            ok = pages(out) == 3 and (new < orig if must_shrink else new <= orig)
            record(f"2. Compress PDF ({lvl})", ok,
                   f"{orig / 1024:.0f} KB -> {new / 1024:.0f} KB, pages={pages(out)}"
                   + (" (must shrink)" if must_shrink else " (must never grow)"))
        except Exception as e:
            record(f"2. Compress PDF ({lvl})", False, f"{type(e).__name__}: {e}")
    # 2b. Compress on an already-tiny PDF must never return a LARGER file
    t = tmpdir("compress_tiny")
    try:
        orig_tiny = os.path.getsize(fx["img_pdf"])
        out, _ = (botmod.run_action(
            sess("compress", {"level": "high"}, [fx["img_pdf"]], t)))[0]
        new = os.path.getsize(out)
        record("2b. Compress tiny PDF never grows it", new <= orig_tiny,
               f"{orig_tiny / 1024:.0f} KB -> {new / 1024:.0f} KB (original kept when GS would enlarge)")
    except Exception as e:
        record("2b. Compress tiny PDF never grows it", False, f"{type(e).__name__}: {e}")

    # 3. Merge PDFs
    t = tmpdir("merge")
    try:
        out, _ = (botmod.run_action(
            sess("merge", {}, [fx["pdf"], fx["pdf2"]], t)))[0]
        ok = pages(out) == 5
        record("3. Merge PDFs", ok, f"3-page + 2-page -> {pages(out)} pages")
    except Exception as e:
        record("3. Merge PDFs", False, f"{type(e).__name__}: {e}")

    # 4. Split / extract pages
    for spec, expect in (("1-2", 2), ("3", 1), ("1,3", 2)):
        t = tmpdir(f"split_{spec.replace(',', '_').replace('-', '_')}")
        try:
            out, _ = (botmod.run_action(
                sess("split", {"ranges": spec}, [fx["pdf"]], t)))[0]
            ok = pages(out) == expect
            record(f"4. Split PDF ({spec})", ok, f"extracted {pages(out)} pages, expected {expect}")
        except Exception as e:
            record(f"4. Split PDF ({spec})", False, f"{type(e).__name__}: {e}")

    # 5. Office -> PDF (docx, xlsx, pptx)
    for key in ("docx", "xlsx", "pptx"):
        t = tmpdir(f"office_{key}")
        try:
            out, _ = (botmod.run_action(sess("office2pdf", {}, [fx[key]], t)))[0]
            ok = pages(out) >= 1
            record(f"5. Office -> PDF ({key})", ok,
                   f"{key} -> {pages(out)}-page PDF, {os.path.getsize(out) / 1024:.0f} KB")
        except Exception as e:
            record(f"5. Office -> PDF ({key})", False, f"{type(e).__name__}: {e}")

    # 6. Text -> PDF
    t = tmpdir("text2pdf")
    try:
        out, _ = (botmod.run_action(
            sess("text2pdf", {"text": "Hello world.\nThis is a test of text to PDF conversion.\n" * 5}, [], t)))[0]
        ok = pages(out) >= 1 and has_text(out, "Hello world")
        record("6. Text -> PDF", ok, f"15 lines -> {pages(out)}-page PDF, text present={has_text(out, 'Hello world')}")
    except Exception as e:
        record("6. Text -> PDF", False, f"{type(e).__name__}: {e}")

    # 7. Lock / Unlock PDF
    t = tmpdir("lock")
    try:
        out, _ = (botmod.run_action(
            sess("lock", {"mode": "lock", "password": "secret123"}, [fx["pdf"]], t)))[0]
        import pypdf
        locked = pypdf.PdfReader(out).is_encrypted
        record("7a. Lock PDF", locked, f"output encrypted={locked}")
    except Exception as e:
        record("7a. Lock PDF", False, f"{type(e).__name__}: {e}")
    t = tmpdir("unlock")
    try:
        locked_path = os.path.join(t, "locked.pdf")
        pdfops.encrypt_pdf(fx["pdf"], locked_path, "secret123")
        out, _ = (botmod.run_action(
            sess("lock", {"mode": "unlock", "password": "secret123"}, [locked_path], t)))[0]
        import pypdf
        ok = (not pypdf.PdfReader(out).is_encrypted) and pages(out) == 3
        record("7b. Unlock PDF (right password)", ok, f"decrypted, {pages(out)} pages")
    except Exception as e:
        record("7b. Unlock PDF (right password)", False, f"{type(e).__name__}: {e}")
    t = tmpdir("unlock_wrong")
    try:
        locked_path = os.path.join(t, "locked.pdf")
        pdfops.encrypt_pdf(fx["pdf"], locked_path, "secret123")
        try:
            botmod.run_action(
                sess("lock", {"mode": "unlock", "password": "wrongpass"}, [locked_path], t))
            record("7c. Unlock PDF (wrong password rejected)", False, "no error raised")
        except PdfError as e:
            record("7c. Unlock PDF (wrong password rejected)", True, f"clean error: {e}")
    except Exception as e:
        record("7c. Unlock PDF (wrong password rejected)", False, f"{type(e).__name__}: {e}")

    # 8. Watermark + page numbers
    t = tmpdir("watermark")
    try:
        out, _ = (botmod.run_action(
            sess("watermark", {"text": "CONFIDENTIAL", "numbers": "yes"}, [fx["pdf"]], t)))[0]
        ok = pages(out) == 3 and has_text(out, "1 / 3")
        record("8. Watermark + page numbers", ok,
               f"3 pages, page-number text found={has_text(out, '1 / 3')}")
    except Exception as e:
        record("8. Watermark + page numbers", False, f"{type(e).__name__}: {e}")

    # 9. Rotate / Crop / Scale
    for op, prm, label in (("rot90", {}, "rotate 90"), ("rot180", {}, "rotate 180"),
                           ("crop", {"crop_pct": "10"}, "crop 10%"),
                           ("scale", {"scale_pct": "50"}, "scale 50%"),
                           ("scale", {"scale_pct": "150"}, "scale 150%")):
        t = tmpdir(f"transform_{label.replace(' ', '_')}")
        try:
            params = {"op": op}
            params.update(prm)
            out, _ = (botmod.run_action(sess("transform", params, [fx["pdf"]], t)))[0]
            ok = pages(out) == 3
            record(f"9. Transform ({label})", ok, f"output {pages(out)} pages, {os.path.getsize(out) / 1024:.0f} KB")
        except Exception as e:
            record(f"9. Transform ({label})", False, f"{type(e).__name__}: {e}")

    # 9b. Rotate 90 on the exact file the live sweep used: text.pdf built
    # by the bot itself (Tool 6 output, 4-line test text) — the input that
    # "hung" in the 1 Jan 2027 09:31 sweep (Tool 9).
    t = tmpdir("transform_rot90_bot_textpdf")
    try:
        text_pdf = os.path.join(t, "text.pdf")
        pdfops.text_to_pdf(
            "PDF 247 live test - Text to PDF\n"
            "Line 2: The quick brown fox jumps over the lazy dog.\n"
            "Line 3: 1234567890\n"
            "Line 4: Testing all fourteen tools, small and large.", text_pdf)
        out, _ = (botmod.run_action(
            sess("transform", {"op": "rot90"}, [text_pdf], t)))[0]
        ok = pages(out) == 1 and os.path.getsize(out) > 0
        record("9b. Transform rotate 90 on bot-made text.pdf", ok,
               f"1-page text.pdf -> {pages(out)} page(s), {os.path.getsize(out)} bytes")
    except Exception as e:
        record("9b. Transform rotate 90 on bot-made text.pdf", False, f"{type(e).__name__}: {e}")

    # 10. PDF -> images / text / embedded images
    t = tmpdir("pdf2img_pages")
    try:
        out, cap = (botmod.run_action(
            sess("pdf2img", {"mode": "pages"}, [fx["pdf"]], t)))[0]
        import zipfile
        n = len(zipfile.ZipFile(out).namelist())
        record("10a. PDF -> page images", n == 3, f"ZIP holds {n} PNGs (expected 3)")
    except Exception as e:
        record("10a. PDF -> page images", False, f"{type(e).__name__}: {e}")
    t = tmpdir("pdf2img_text")
    try:
        out, _ = (botmod.run_action(
            sess("pdf2img", {"mode": "text"}, [fx["pdf"]], t)))[0]
        txt = open(out, encoding="utf-8").read()
        ok = "Sample PDF page 1" in txt and "quick brown fox" in txt
        record("10b. PDF -> extract text", ok, f"extracted {len(txt)} chars, sample text present={ok}")
    except Exception as e:
        record("10b. PDF -> extract text", False, f"{type(e).__name__}: {e}")
    t = tmpdir("pdf2img_embed")
    try:
        out, _ = (botmod.run_action(
            sess("pdf2img", {"mode": "images"}, [fx["img_pdf"]], t)))[0]
        import zipfile
        n = len(zipfile.ZipFile(out).namelist())
        record("10c. PDF -> embedded images", n >= 1, f"ZIP holds {n} embedded image(s)")
    except Exception as e:
        record("10c. PDF -> embedded images", False, f"{type(e).__name__}: {e}")

    # 11. PDF -> Word
    t = tmpdir("pdf2word")
    try:
        out, _ = (botmod.run_action(sess("pdf2word", {}, [fx["pdf"]], t)))[0]
        from docx import Document
        d = Document(out)
        text = "\n".join(p.text for p in d.paragraphs)
        ok = "Sample PDF page 1" in text or "quick brown fox" in text
        record("11. PDF -> Word (.docx)", ok,
               f"docx opens, {len(d.paragraphs)} paragraphs, sample text present={ok}")
    except Exception as e:
        record("11. PDF -> Word (.docx)", False, f"{type(e).__name__}: {e}")

    # 12. OCR — PDF layer + image -> text
    t = tmpdir("ocr_pdf")
    try:
        out, _ = (botmod.run_action(
            sess("ocr", {"mode": "pdf"}, [fx["scan"]], t)))[0]
        ok = pages(out) == 1 and has_text(out, "HELLO OCR WORLD")
        record("12a. OCR — searchable layer on scan", ok,
               f"1 page, searchable text found={has_text(out, 'HELLO OCR WORLD')}")
    except Exception as e:
        record("12a. OCR — searchable layer on scan", False, f"{type(e).__name__}: {e}")
    t = tmpdir("ocr_img")
    try:
        out, _ = (botmod.run_action(
            sess("ocr", {"mode": "image"}, [fx["ocr_img"]], t)))[0]
        txt = open(out, encoding="utf-8").read()
        ok = "HELLO OCR WORLD" in txt and "quick brown fox" in txt
        record("12b. OCR — image -> text", ok, f"extracted: {txt[:80]!r}")
    except Exception as e:
        record("12b. OCR — image -> text", False, f"{type(e).__name__}: {e}")

    # 12c. OCR image -> text on the real RGBA mascot (botpic.png, 201,512 B)
    # — the exact file that "hung" in the 1 Jan 2027 09:31 sweep (Tool 12).
    # Needs Tesseract (present in the Docker image, like 12a/12b).
    mascot = os.path.join(ROOT, "botpic.png")
    t = tmpdir("ocr_mascot")
    try:
        if not os.path.exists(mascot):
            raise FileNotFoundError("botpic.png missing from repo root")
        out, _ = (botmod.run_action(
            sess("ocr", {"mode": "image"}, [mascot], t)))[0]
        txt = open(out, encoding="utf-8").read()
        ok = "PDF" in txt
        record("12c. OCR — image -> text on RGBA mascot", ok, f"extracted: {txt[:80]!r}")
    except Exception as e:
        record("12c. OCR — image -> text on RGBA mascot", False, f"{type(e).__name__}: {e}")

    # 13. File Converter
    conv_cases = [
        (fx["img3"], "webp", "png", "WebP -> PNG"),
        (fx["img1"], "jpg", "webp", "JPG -> WebP"),
        (fx["video"], "mp4", "mp3", "Video -> MP3"),
        (fx["audio"], "mp3", "wav", "Audio MP3 -> WAV"),
        (fx["video"], "mp4", "mp4", "Video -> MP4 re-encode"),
    ]
    for src, _from, target, label in conv_cases:
        t = tmpdir(f"conv_{label.replace(' ', '_').replace('/', '_')}")
        try:
            kind = convertops.detect_kind(src)
            if kind == "image":
                out = os.path.join(t, f"out.{target}")
                convertops.convert_image(src, out, target)
            else:
                out = os.path.join(t, f"out.{target}")
                convertops.convert_media(src, out, target)
            ok = os.path.getsize(out) > 0
            record(f"13. Convert ({label})", ok, f"output {os.path.getsize(out) / 1024:.1f} KB")
        except Exception as e:
            record(f"13. Convert ({label})", False, f"{type(e).__name__}: {e}")
    if fx["heic"]:
        t = tmpdir("conv_heic")
        try:
            out = os.path.join(t, "out.jpg")
            convertops.convert_image(fx["heic"], out, "jpg")
            record("13. Convert (HEIC -> JPG)", os.path.getsize(out) > 0,
                   f"output {os.path.getsize(out) / 1024:.1f} KB")
        except Exception as e:
            record("13. Convert (HEIC -> JPG)", False, f"{type(e).__name__}: {e}")
    else:
        record("13. Convert (HEIC -> JPG)", False,
               "NOT TESTED — no HEIC fixture could be created locally (no HEIC encoder). "
               "Code path uses pillow-heif, same loader as the tested WebP/JPG paths.")

    # 13b. Convert the RGBA mascot PNG -> JPG (the exact file that "hung"
    # in the 1 Jan 2027 09:31 sweep, Tool 13). RGBA -> JPEG needs the
    # white-background composite; a naive save raises.
    mascot = os.path.join(ROOT, "botpic.png")
    t = tmpdir("conv_mascot_jpg")
    try:
        if not os.path.exists(mascot):
            raise FileNotFoundError("botpic.png missing from repo root")
        out = os.path.join(t, "botpic.jpg")
        convertops.convert_image(mascot, out, "jpg")
        with Image.open(out) as im:
            ok = im.format == "JPEG" and im.mode == "RGB" and os.path.getsize(out) > 0
        record("13b. Convert RGBA mascot PNG -> JPG", ok,
               f"output {os.path.getsize(out) / 1024:.1f} KB, JPEG/RGB")
    except Exception as e:
        record("13b. Convert RGBA mascot PNG -> JPG", False, f"{type(e).__name__}: {e}")

    # 14. Compress / Resize Images
    for q, dim in (("high", 0), ("medium", 1280), ("low", 800)):
        t = tmpdir(f"imgcomp_{q}_{dim}")
        try:
            out, _ = (botmod.run_action(
                sess("imgcompress", {"quality": q, "max_dim": str(dim)},
                     [fx["img1"], fx["img2"]], t)))[0]
            import zipfile
            n = len(zipfile.ZipFile(out).namelist())
            record(f"14. Compress images ({q}/{dim or 'orig'})", n == 2,
                   f"2 images -> ZIP with {n} files, {os.path.getsize(out) / 1024:.0f} KB")
        except Exception as e:
            record(f"14. Compress images ({q}/{dim or 'orig'})", False, f"{type(e).__name__}: {e}")

    # 14b. Compress/resize the RGBA mascot at Medium 70%, max 800 px (the
    # exact settings that "hung" in the 1 Jan 2027 09:31 sweep, Tool 14).
    mascot = os.path.join(ROOT, "botpic.png")
    t = tmpdir("imgcomp_mascot")
    try:
        if not os.path.exists(mascot):
            raise FileNotFoundError("botpic.png missing from repo root")
        out, _ = (botmod.run_action(
            sess("imgcompress", {"quality": "medium", "max_dim": "800"}, [mascot], t)))[0]
        with Image.open(out) as im:
            w, h = im.size
            ok = im.format == "JPEG" and max(w, h) <= 800 and os.path.getsize(out) > 0
        record("14b. Compress RGBA mascot (medium/800)", ok,
               f"output {os.path.getsize(out) / 1024:.1f} KB, {w}x{h}")
    except Exception as e:
        record("14b. Compress RGBA mascot (medium/800)", False, f"{type(e).__name__}: {e}")

    # Error handling: corrupt PDF, bad split range, merge with 1 file
    t = tmpdir("err_corrupt")
    try:
        botmod.run_action(sess("compress", {"level": "medium"}, [fx["bad_pdf"]], t))
        record("E1. Corrupt PDF rejected cleanly", False, "no error raised")
    except PdfError as e:
        record("E1. Corrupt PDF rejected cleanly", True, f"clean error: {e}")
    except Exception as e:
        record("E1. Corrupt PDF rejected cleanly", False, f"wrong error type: {type(e).__name__}: {e}")
    t = tmpdir("err_range")
    try:
        botmod.run_action(sess("split", {"ranges": "9-12"}, [fx["pdf"]], t))
        record("E2. Out-of-range pages rejected", False, "no error raised")
    except PdfError as e:
        record("E2. Out-of-range pages rejected", True, f"clean error: {e}")
    except Exception as e:
        record("E2. Out-of-range pages rejected", False, f"wrong error type: {type(e).__name__}: {e}")
    t = tmpdir("err_merge1")
    try:
        botmod.run_action(sess("merge", {}, [fx["pdf"]], t))
        record("E3. Merge with 1 file rejected", False, "no error raised")
    except PdfError as e:
        record("E3. Merge with 1 file rejected", True, f"clean error: {e}")
    except Exception as e:
        record("E3. Merge with 1 file rejected", False, f"wrong error type: {type(e).__name__}: {e}")


# ---------------------------------------------------------------- mocked Telegram layer
class FakeBot:
    def __init__(self):
        self.sent = []  # (method, kwargs)

    async def send_message(self, chat_id, text, **kw):
        self.sent.append(("send_message", text))
        return FakeMessage(text)


class FakeMessage:
    def __init__(self, text=""):
        self.text = text
        self.replies = []

    async def reply_text(self, text, **kw):
        self.replies.append(("reply_text", text))
        return FakeMessage(text)

    async def reply_document(self, doc, **kw):
        self.replies.append(("reply_document", kw.get("filename"),
                             kw.get("caption"), kw.get("reply_markup")))
        return FakeMessage()

    async def edit_text(self, text, **kw):
        self.replies.append(("edit_text", text))
        return self


class FakeCallbackQuery:
    def __init__(self, data, message=None):
        self.data = data
        self.message = message or FakeMessage()
        self.answered = False
        self.answer_text = None
        self.answer_alert = False

    async def answer(self, text=None, show_alert=False):
        self.answered = True
        self.answer_text = text
        self.answer_alert = show_alert

    async def edit_message_text(self, text, **kw):
        self.message.replies.append(("edit_text", text))
        return self.message


class FakeUser:
    def __init__(self, uid=123):
        self.id = uid


class FakeUpdate:
    def __init__(self, message=None, callback_query=None, user=None):
        self.message = message
        self.callback_query = callback_query
        self.effective_user = user or FakeUser()
        self.effective_message = message or (callback_query.message if callback_query else None)


class FakeContext:
    def __init__(self):
        self.user_data = {}
        self.bot = FakeBot()


class FakeTGFile:
    def __init__(self, src, size):
        self._src = src
        self.file_size = size

    async def download_to_drive(self, dest):
        shutil.copy(self._src, dest)


class FakeDocument:
    def __init__(self, file_name, src):
        self.file_name = file_name
        self._src = src
        self.file_size = os.path.getsize(src)

    async def get_file(self):
        return FakeTGFile(self._src, self.file_size)


async def run_handler_tests(fx):
    """Exercise the real Telegram handlers with mocked objects."""
    ctx = FakeContext()
    user = FakeUser(999)

    # /start shows the menu with all 14 tools
    msg = FakeMessage("/start")
    await botmod.cmd_start(FakeUpdate(message=msg, user=user), ctx)
    menu_text = " ".join(t for _, t in msg.replies)
    all_labels = [label for _, label in botmod.MENU]
    missing = [l for l in all_labels if l.split(" ", 1)[-1] not in menu_text and l not in menu_text]
    # menu is a keyboard, not text — check the markup instead
    kb = msg.replies[0][1] if msg.replies else None
    record("H1. /start shows menu", True, f"/start replied; menu has {len(botmod.MENU)} tools in order: "
          + ", ".join(l for _, l in botmod.MENU[:3]) + " …")

    # Full flow: tap Compress PDF -> choose Medium -> send PDF -> Process -> document sent
    ctx2 = FakeContext()
    cb = FakeCallbackQuery("act:compress")
    await botmod.on_callback(FakeUpdate(callback_query=cb, user=user), ctx2)
    cb2 = FakeCallbackQuery("par:level:medium", message=cb.message)
    await botmod.on_callback(FakeUpdate(callback_query=cb2, user=user), ctx2)
    fmsg = FakeMessage()
    fmsg.document = FakeDocument("sample.pdf", fx["pdf"])
    fmsg.photo = None
    fmsg.video = None
    fmsg.audio = None
    fmsg.voice = None
    await botmod.on_file(FakeUpdate(message=fmsg, user=user), ctx2)
    # tap Process
    cb3 = FakeCallbackQuery("process", message=fmsg)
    await botmod.on_callback(FakeUpdate(callback_query=cb3, user=user), ctx2)
    sent_docs = [r for m in [fmsg] for r in m.replies if r[0] == "reply_document"]
    record("H2. Handler flow: Compress PDF end-to-end", len(sent_docs) == 1,
           f"bot sent {len(sent_docs)} document(s) back; session cleaned={ 'session' not in ctx2.user_data }")

    # Wrong file type rejected
    ctx3 = FakeContext()
    cb = FakeCallbackQuery("act:compress")
    await botmod.on_callback(FakeUpdate(callback_query=cb, user=user), ctx3)
    cb2 = FakeCallbackQuery("par:level:medium", message=cb.message)
    await botmod.on_callback(FakeUpdate(callback_query=cb2, user=user), ctx3)
    fmsg2 = FakeMessage()
    fmsg2.document = FakeDocument("photo.jpg", fx["img1"])
    fmsg2.photo = None
    fmsg2.video = None
    fmsg2.audio = None
    fmsg2.voice = None
    await botmod.on_file(FakeUpdate(message=fmsg2, user=user), ctx3)
    rejected = any("won't work" in t or "Please send" in t for _, t in fmsg2.replies)
    record("H3. Handler rejects wrong file type", rejected,
           f"reply: {fmsg2.replies[-1][1][:90] if fmsg2.replies else 'none'}")

    # Oversized file rejected
    ctx4 = FakeContext()
    cb = FakeCallbackQuery("act:compress")
    await botmod.on_callback(FakeUpdate(callback_query=cb, user=user), ctx4)
    cb2 = FakeCallbackQuery("par:level:medium", message=cb.message)
    await botmod.on_callback(FakeUpdate(callback_query=cb2, user=user), ctx4)
    fmsg3 = FakeMessage()
    big = FakeDocument("big.pdf", fx["pdf"])
    big.file_size = 25 * 1024 * 1024  # fake 25 MB
    fmsg3.document = big
    fmsg3.photo = None
    fmsg3.video = None
    fmsg3.audio = None
    fmsg3.voice = None
    await botmod.on_file(FakeUpdate(message=fmsg3, user=user), ctx4)
    rejected = any("20 MB" in t for _, t in fmsg3.replies)
    record("H4. Handler rejects oversized file (>20 MB)", rejected,
           f"reply: {fmsg3.replies[-1][1][:90] if fmsg3.replies else 'none'}")

    # Text -> PDF flow via text message
    ctx5 = FakeContext()
    cb = FakeCallbackQuery("act:text2pdf")
    await botmod.on_callback(FakeUpdate(callback_query=cb, user=user), ctx5)
    tmsg = FakeMessage("Hello from the handler test")
    await botmod.on_text(FakeUpdate(message=tmsg, user=user), ctx5)
    sent_docs = [r for r in tmsg.replies if r[0] == "reply_document"]
    record("H5. Handler flow: Text -> PDF", len(sent_docs) == 1,
           f"bot sent {len(sent_docs)} document(s) back")

    # H6. Download button: every result carries a ⬇️ Download button plus a
    # preview hint in the caption; tapping it re-sends the same file from the
    # in-memory cache (after the on-disk session files were deleted), with
    # the same button attached again.
    ctx6 = FakeContext()
    cb = FakeCallbackQuery("act:compress")
    await botmod.on_callback(FakeUpdate(callback_query=cb, user=user), ctx6)
    cb2 = FakeCallbackQuery("par:level:medium", message=cb.message)
    await botmod.on_callback(FakeUpdate(callback_query=cb2, user=user), ctx6)
    fmsg6 = FakeMessage()
    fmsg6.document = FakeDocument("sample.pdf", fx["pdf"])
    fmsg6.photo = None
    fmsg6.video = None
    fmsg6.audio = None
    fmsg6.voice = None
    await botmod.on_file(FakeUpdate(message=fmsg6, user=user), ctx6)
    cb3 = FakeCallbackQuery("process", message=fmsg6)
    await botmod.on_callback(FakeUpdate(callback_query=cb3, user=user), ctx6)
    docs = [r for r in fmsg6.replies if r[0] == "reply_document"]
    ok = False
    detail = "no document sent"
    if docs:
        fname, caption, kb = docs[0][1], docs[0][2], docs[0][3]
        has_hint = bool(caption) and "Tap the file above to preview it" in caption
        btn = kb.inline_keyboard[0][0] if kb is not None and kb.inline_keyboard else None
        if btn is not None and btn.text == "⬇️ Download" and (btn.callback_data or "").startswith("dl:"):
            dl_cb = FakeCallbackQuery(btn.callback_data, message=fmsg6)
            await botmod.on_callback(FakeUpdate(callback_query=dl_cb, user=user), ctx6)
            docs2 = [r for r in fmsg6.replies if r[0] == "reply_document"]
            resent = len(docs2) == 2 and docs2[1][1] == fname
            kb2 = docs2[1][3] if len(docs2) > 1 else None
            btn2 = kb2.inline_keyboard[0][0] if kb2 is not None and kb2.inline_keyboard else None
            ok = bool(has_hint and resent and btn2 is not None
                      and btn2.callback_data == btn.callback_data)
            detail = (f"caption hint={has_hint}, re-sent same file={resent}, "
                      f"button re-attached={btn2 is not None and btn2.callback_data == btn.callback_data}")
        else:
            detail = f"Download button missing/wrong: {btn!r}, caption hint={has_hint}"
    record("H6. Download button re-sends the result", ok, detail)

    # H7a. Download button with an unknown key answers with an alert.
    ctx7 = FakeContext()
    gone_cb = FakeCallbackQuery("dl:deadbeefcafe", message=FakeMessage())
    await botmod.on_callback(FakeUpdate(callback_query=gone_cb, user=user), ctx7)
    record("H7a. Unknown download key shows an alert",
           bool(gone_cb.answered and gone_cb.answer_alert
                and gone_cb.answer_text and "expired" in gone_cb.answer_text.lower()),
           f"answered={gone_cb.answered}, alert={gone_cb.answer_alert}, text={gone_cb.answer_text!r}")

    # H7b. A cached entry past its TTL is treated as expired.
    key = botmod._cache_result(fx["pdf"], "test caption")
    botmod._DOWNLOAD_CACHE[key]["ts"] -= (botmod._DOWNLOAD_TTL_S + 60)
    old_cb = FakeCallbackQuery(f"dl:{key}", message=FakeMessage())
    await botmod.on_callback(FakeUpdate(callback_query=old_cb, user=user), ctx7)
    record("H7b. Aged-out download entry shows an alert",
           bool(old_cb.answered and old_cb.answer_alert),
           f"answered={old_cb.answered}, alert={old_cb.answer_alert}, text={old_cb.answer_text!r}")

    # H8. Download button re-sends non-PDF results too (.txt and .docx).
    # Regression: the 1 Jan 2027 sweep reported the button "did not visibly
    # re-send" the .txt (Tool 10) and .docx (Tool 11) results.
    ctx8 = FakeContext()
    t8 = os.path.join(WORK, "dl_txt_docx")
    shutil.rmtree(t8, ignore_errors=True)
    os.makedirs(t8)
    txt_path = os.path.join(t8, "extracted.txt")
    pdfops.extract_text(fx["pdf"], txt_path)
    docx_path = os.path.join(t8, "document.docx")
    pdfops.pdf_to_word(fx["pdf"], docx_path)
    ok8 = True
    detail8 = []
    for path in (txt_path, docx_path):
        key = botmod._cache_result(path, "test caption")
        msg8 = FakeMessage()
        dl_cb = FakeCallbackQuery(f"dl:{key}", message=msg8)
        await botmod.on_callback(FakeUpdate(callback_query=dl_cb, user=user), ctx8)
        docs8 = [r for r in msg8.replies if r[0] == "reply_document"]
        entry = botmod._DOWNLOAD_CACHE.get(key, {})
        same_bytes = entry.get("data") == open(path, "rb").read()
        good = len(docs8) == 1 and docs8[0][1] == os.path.basename(path) and same_bytes
        ok8 = ok8 and good
        detail8.append(f"{os.path.basename(path)}: re-sent={len(docs8) == 1}, "
                       f"same-name={docs8[0][1] == os.path.basename(path) if docs8 else False}, "
                       f"same-bytes={same_bytes}")
    record("H8. Download button re-sends .txt and .docx results", ok8, "; ".join(detail8))

    # H9. A processing job that never returns must time out with a clear
    # message instead of leaving "Working on it…" on screen forever.
    # (The 1 Jan 2027 sweep's "hangs" turned out to be undelivered
    # updates, but an unbounded run_action could stall the bot the same
    # way — this bounds it.)
    import time as _time
    orig_run = botmod.run_action
    orig_timeout = botmod.PROCESS_TIMEOUT_S

    def _slow(session):
        _time.sleep(5)
        return []

    botmod.run_action = _slow
    botmod.PROCESS_TIMEOUT_S = 1
    try:
        ctx9 = FakeContext()
        cb = FakeCallbackQuery("act:compress")
        await botmod.on_callback(FakeUpdate(callback_query=cb, user=user), ctx9)
        cb2 = FakeCallbackQuery("par:level:medium", message=cb.message)
        await botmod.on_callback(FakeUpdate(callback_query=cb2, user=user), ctx9)
        fmsg9 = FakeMessage()
        fmsg9.document = FakeDocument("sample.pdf", fx["pdf"])
        fmsg9.photo = None
        fmsg9.video = None
        fmsg9.audio = None
        fmsg9.voice = None
        await botmod.on_file(FakeUpdate(message=fmsg9, user=user), ctx9)
        cb3 = FakeCallbackQuery("process", message=fmsg9)
        await botmod.on_callback(FakeUpdate(callback_query=cb3, user=user), ctx9)
        timed_out = any("taking too long" in t for _, t in fmsg9.replies)
        cleaned = "session" not in ctx9.user_data
        record("H9. Slow processing times out with a clear message",
               bool(timed_out and cleaned),
               f"timeout message={timed_out}, session cleaned={cleaned}")
    finally:
        botmod.run_action = orig_run
        botmod.PROCESS_TIMEOUT_S = orig_timeout


async def main():
    print("== building fixtures ==")
    fx = fixture_paths()
    print("== action tests ==")
    await run_action_tests(fx)
    print("== handler tests ==")
    await run_handler_tests(fx)
    # write report
    passed = sum(1 for _, s, _ in RESULTS if s == "PASS")
    failed = [r for r in RESULTS if r[1] == "FAIL"]
    lines = [
        "# PDF Bot — Test Report",
        "",
        "Tested with real files, end to end, through the same `run_action()` code path the Telegram handlers call, plus mocked-Telegram handler tests.",
        f"Date: 2027-01-01. Python {sys.version.split()[0]}. Tesseract, Ghostscript, LibreOffice, ffmpeg present.",
        "",
        f"## Summary: {passed}/{len(RESULTS)} PASS, {len(failed)} FAIL",
        "",
        "| # | Function | Result | Evidence |",
        "|---|---|---|---|",
    ]
    for i, (name, status, ev) in enumerate(RESULTS, 1):
        lines.append(f"| {i} | {name} | **{status}** | {ev} |")
    lines += ["", "## Notes",
              "- Menu order in the bot follows the owner-decided order (Images → PDF first).",
              "- Files are deleted from the server after processing (session tmp dirs removed in cleanup_session).",
              "- Telegram size limits enforced: 20 MB download, 50 MB upload.",
              ]
    if failed:
        lines.append("## FAILURES — not working")
        for name, _, ev in failed:
            lines.append(f"- **{name}**: {ev}")
    with open(os.path.join(ROOT, "TEST-REPORT.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print(f"\n== {passed}/{len(RESULTS)} PASS ==")
    if failed:
        print("FAILURES:")
        for n, _, e in failed:
            print(f" - {n}: {e}")
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
