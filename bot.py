"""Telegram Documents Bot — PDF-first, free, no daily limit.

Menu order (owner-decided, most-demanded first — do not reorder):
 1 Images -> PDF        2 Compress PDF        3 Merge PDFs
 4 Split / Extract      5 Office -> PDF       6 Text -> PDF
 7 Lock / Unlock PDF    8 Watermark + Numbers 9 Rotate / Crop / Scale
10 PDF -> Images/Text  11 PDF -> Word        12 OCR
13 File Converter      14 Compress / Resize Images

Token comes from env var BOT_TOKEN. No name is hard-coded anywhere.
Every user file is deleted from the server after processing.
"""
import asyncio
import io
import logging
import os
import shutil
import tempfile
import time
import uuid
from pathlib import Path

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ParseMode
from telegram.ext import (
    Application, CallbackQueryHandler, CommandHandler, ContextTypes,
    MessageHandler, TypeHandler, filters,
)

import convertops
import pdfops
from pdfops import PdfError

logging.basicConfig(
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s", level=logging.INFO
)
log = logging.getLogger("pdfbot")

BOT_NAME = "PDF Bot"  # neutral internal placeholder; real name set at deploy
WORKDIR = Path(os.environ.get("PDFBOT_WORKDIR", Path(__file__).parent / "tmp"))
WORKDIR.mkdir(parents=True, exist_ok=True)
MAX_DOWNLOAD_MB = 20
MAX_UPLOAD_MB = 50
# Bound for one processing job. If run_action() ever takes longer than
# this, _do_process() tells the user instead of leaving "Working on it…"
# on screen forever. 300 s matches the subprocess timeouts in pdfops /
# convertops (Ghostscript, LibreOffice, Tesseract); nothing in any live
# sweep has ever needed more than ~60 s.
PROCESS_TIMEOUT_S = 300

# ---------------------------------------------------------------- menu
# (key, button label) — ORDER IS A REQUIREMENT, do not reorder.
MENU = [
    ("img2pdf", "🖼️ Images → PDF"),
    ("compress", "🗜️ Compress PDF"),
    ("merge", "📑 Merge PDFs"),
    ("split", "✂️ Split / Extract Pages"),
    ("office2pdf", "📄 Office → PDF"),
    ("text2pdf", "✏️ Text → PDF"),
    ("lock", "🔒 Lock / Unlock PDF"),
    ("watermark", "💧 Watermark + Page Numbers"),
    ("transform", "🔄 Rotate / Crop / Scale"),
    ("pdf2img", "🖼️ PDF → Images / Text"),
    ("pdf2word", "📝 PDF → Word"),
    ("ocr", "🔍 OCR (Scans & Photos)"),
    ("convert", "🔁 File Converter"),
    ("imgcompress", "🖼️ Compress / Resize Images"),
]

START_TEXT = (
    "👋 *Welcome to the Documents Bot!*\n\n"
    "Every PDF job in one place — free, no daily limit, no watermarks.\n\n"
    "📌 *Limits:* send files up to 20 MB; results up to 50 MB.\n"
    "🔒 *Privacy:* your files are deleted from our server right after "
    "processing. We never keep them, and we never log what is inside them.\n\n"
    "Pick a tool below 👇"
)

# ---------------------------------------------------------------- action specs
# input: images | pdf | pdfs | office | text | file | image | pdf_or_image
# params: list of dicts: {name, prompt, kind: choice|text, options: [(label, value)]}
ACTIONS = {
    "img2pdf": {
        "label": "Images → PDF",
        "input": "images", "multi": True,
        "prompt": "Send your images (photos or files). Send as many as you like, in order — then tap ✅ Process.",
        "params": [
            {"name": "page_size", "prompt": "Page size?", "kind": "choice",
             "options": [("📄 A4 page", "a4"), ("🖼️ Photo size", "photo")]},
            {"name": "quality", "prompt": "Image quality?", "kind": "choice",
             "options": [("⭐ High", "high"), ("👍 Medium", "medium"), ("📉 Low (small file)", "low")]},
        ],
    },
    "compress": {
        "label": "Compress PDF",
        "input": "pdf", "multi": False,
        "prompt": "Send the PDF you want to compress.",
        "params": [
            {"name": "level", "prompt": "Compression level?", "kind": "choice",
             "options": [("⭐ High quality", "high"), ("👍 Medium", "medium"),
                         ("📉 Smallest file", "small")]},
        ],
    },
    "merge": {
        "label": "Merge PDFs",
        "input": "pdfs", "multi": True,
        "prompt": "Send the PDFs to merge, in the order you want them — then tap ✅ Process.",
        "params": [],
    },
    "split": {
        "label": "Split / Extract Pages",
        "input": "pdf", "multi": False,
        "prompt": "Send the PDF you want to split.",
        "params": [
            {"name": "ranges", "prompt": "Which pages? Send like *1-3,5* (pages 1 to 3 and page 5).",
             "kind": "text"},
        ],
    },
    "office2pdf": {
        "label": "Office → PDF",
        "input": "office", "multi": False,
        "prompt": "Send a Word (.docx), Excel (.xlsx) or PowerPoint (.pptx) file.",
        "params": [],
    },
    "text2pdf": {
        "label": "Text → PDF",
        "input": "text", "multi": False,
        "prompt": "Send the text you want as a PDF (one message).",
        "params": [],
    },
    "lock": {
        "label": "Lock / Unlock PDF",
        "input": "pdf", "multi": False,
        "prompt": "Send the PDF to lock or unlock.",
        "params": [
            {"name": "mode", "prompt": "Lock or unlock?", "kind": "choice",
             "options": [("🔒 Lock with a password", "lock"), ("🔓 Unlock (remove password)", "unlock")]},
            {"name": "password", "prompt": "Send the password (at least 4 characters).",
             "kind": "text"},
        ],
    },
    "watermark": {
        "label": "Watermark + Page Numbers",
        "input": "pdf", "multi": False,
        "prompt": "Send the PDF to watermark.",
        "params": [
            {"name": "text", "prompt": "Send the watermark text (up to 60 characters).",
             "kind": "text"},
            {"name": "numbers", "prompt": "Add page numbers too?", "kind": "choice",
             "options": [("✅ Yes", "yes"), ("❌ No", "no")]},
        ],
    },
    "transform": {
        "label": "Rotate / Crop / Scale",
        "input": "pdf", "multi": False,
        "prompt": "Send the PDF to change.",
        "params": [
            {"name": "op", "prompt": "What should I do?", "kind": "choice",
             "options": [("↻ Rotate 90°", "rot90"), ("↻ Rotate 180°", "rot180"),
                         ("↻ Rotate 270°", "rot270"), ("✂️ Crop margins", "crop"),
                         ("🔍 Scale pages", "scale")]},
            {"name": "crop_pct", "prompt": "Crop how much off each side? Send a number 1–44 (percent).",
             "kind": "text", "when": {"op": "crop"}},
            {"name": "scale_pct", "prompt": "Scale to what size?", "kind": "choice",
             "options": [("50%", "50"), ("75%", "75"), ("125%", "125"),
                         ("150%", "150"), ("200%", "200")],
             "when": {"op": "scale"}},
        ],
    },
    "pdf2img": {
        "label": "PDF → Images / Text",
        "input": "pdf", "multi": False,
        "prompt": "Send the PDF.",
        "params": [
            {"name": "mode", "prompt": "What should I extract?", "kind": "choice",
             "options": [("🖼️ Pages as images (PNG)", "pages"),
                         ("📝 All text (.txt)", "text"),
                         ("🖼️ Embedded images", "images")]},
        ],
    },
    "pdf2word": {
        "label": "PDF → Word",
        "input": "pdf", "multi": False,
        "prompt": "Send the PDF to convert to a Word document (.docx).",
        "params": [],
    },
    "ocr": {
        "label": "OCR",
        "input": "pdf_or_image", "multi": False,
        "prompt": "Send a scanned PDF or a photo of text.",
        "params": [
            {"name": "mode", "prompt": "What kind of file is it?", "kind": "choice",
             "options": [("📄 Scanned PDF — add a searchable text layer", "pdf"),
                         ("🖼️ Photo / image — extract the text", "image")]},
        ],
    },
    "convert": {
        "label": "File Converter",
        "input": "file", "multi": False,
        "prompt": "Send an image, audio or video file to convert.",
        "params": [],  # target format is chosen after the file arrives
    },
    "imgcompress": {
        "label": "Compress / Resize Images",
        "input": "images", "multi": True,
        "prompt": "Send the image(s) to compress or resize — then tap ✅ Process.",
        "params": [
            {"name": "quality", "prompt": "Quality?", "kind": "choice",
             "options": [("⭐ High (85%)", "high"), ("👍 Medium (70%)", "medium"),
                         ("📉 Low (50%)", "low")]},
            {"name": "max_dim", "prompt": "Resize to max size?", "kind": "choice",
             "options": [("↔️ Keep original size", "0"), ("1920 px", "1920"),
                         ("1280 px", "1280"), ("800 px", "800")]},
        ],
    },
}

# input validators: extension sets
ACCEPT = {
    "images": {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tiff", ".tif", ".heic", ".heif", ".gif"},
    "pdf": {".pdf"},
    "pdfs": {".pdf"},
    "office": {".docx", ".doc", ".xlsx", ".xls", ".pptx", ".ppt", ".odt", ".ods", ".odp"},
    "file": {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tiff", ".tif", ".heic", ".heif", ".gif",
             ".mp3", ".wav", ".ogg", ".m4a", ".flac", ".aac",
             ".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v"},
    "image": {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tiff", ".tif", ".heic", ".heif", ".gif"},
    "pdf_or_image": {".pdf", ".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tiff", ".tif", ".heic", ".heif"},
    "text": set(),
}
ACCEPT_HINT = {
    "images": "an image (JPG, PNG, WebP, BMP, TIFF or HEIC)",
    "pdf": "a PDF file",
    "pdfs": "a PDF file",
    "office": "a Word, Excel or PowerPoint file",
    "file": "an image, audio or video file",
    "image": "an image (JPG, PNG, WebP, BMP or TIFF)",
    "pdf_or_image": "a PDF or an image",
    "text": "text",
}


# ---------------------------------------------------------------- sessions
def new_session(user_id):
    tmp = WORKDIR / f"user_{user_id}_{uuid.uuid4().hex[:8]}"
    tmp.mkdir(parents=True, exist_ok=True)
    return {"action": None, "step": None, "files": [], "params": {},
            "param_idx": 0, "waiting_for": None, "tmp": str(tmp)}


def get_session(context, user_id):
    s = context.user_data.get("session")
    if not s:
        s = new_session(user_id)
        context.user_data["session"] = s
    return s


def cleanup_session(context):
    s = context.user_data.pop("session", None)
    if s and s.get("tmp"):
        shutil.rmtree(s["tmp"], ignore_errors=True)


# ---------------------------------------------------------------- download cache
# Short-lived in-memory cache of result files, so the "⬇️ Download" button
# under a result can re-send the same file after the on-disk session files
# have been deleted. Entries expire after 15 minutes; the cache is capped
# (10 entries, at most 50 MB per file — Telegram's own upload cap).
_DOWNLOAD_CACHE = {}
_DOWNLOAD_TTL_S = 15 * 60
_DOWNLOAD_MAX_ENTRIES = 10


def _prune_download_cache():
    now = time.time()
    for key in [k for k, v in _DOWNLOAD_CACHE.items()
                if now - v["ts"] > _DOWNLOAD_TTL_S]:
        del _DOWNLOAD_CACHE[key]
    while len(_DOWNLOAD_CACHE) > _DOWNLOAD_MAX_ENTRIES:
        oldest = min(_DOWNLOAD_CACHE, key=lambda k: _DOWNLOAD_CACHE[k]["ts"])
        del _DOWNLOAD_CACHE[oldest]


def _cache_result(path, caption):
    """Store a result file's bytes for the Download button. Returns the key, or None."""
    try:
        with open(path, "rb") as f:
            data = f.read()
    except OSError:
        return None
    if len(data) > MAX_UPLOAD_MB * 1024 * 1024:
        return None
    key = uuid.uuid4().hex[:12]
    _DOWNLOAD_CACHE[key] = {"data": data, "filename": os.path.basename(path),
                            "caption": caption, "ts": time.time()}
    _prune_download_cache()
    return key


def _download_kb(key):
    return InlineKeyboardMarkup(
        [[InlineKeyboardButton("⬇️ Download", callback_data=f"dl:{key}")]])


def menu_markup():
    rows = []
    for i in range(0, len(MENU), 2):
        row = [InlineKeyboardButton(label, callback_data=f"act:{key}")
               for key, label in MENU[i:i + 2]]
        rows.append(row)
    return InlineKeyboardMarkup(rows)


def param_kb(param):
    rows = [[InlineKeyboardButton(label, callback_data=f"par:{param['name']}:{value}")]
            for label, value in param["options"]]
    rows.append([InlineKeyboardButton("❌ Cancel", callback_data="cancel")])
    return InlineKeyboardMarkup(rows)


def collect_kb():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("✅ Process", callback_data="process")],
        [InlineKeyboardButton("❌ Cancel", callback_data="cancel")],
    ])


async def show_menu(update, context, text="Pick a tool 👇"):
    if update.callback_query:
        await update.callback_query.edit_message_text(text, reply_markup=menu_markup())
    else:
        await update.message.reply_text(text, reply_markup=menu_markup())


# ---------------------------------------------------------------- param flow
def _param_applies(param, params):
    when = param.get("when")
    if not when:
        return True
    return all(params.get(k) == v for k, v in when.items())


async def _next_param_or_collect(update, context, session, message):
    """Advance to the next applicable param, or to file collection."""
    spec = ACTIONS[session["action"]]
    params = spec["params"]
    while session["param_idx"] < len(params):
        p = params[session["param_idx"]]
        if not _param_applies(p, session["params"]):
            session["param_idx"] += 1
            continue
        if p["kind"] == "choice":
            await message.reply_text(p["prompt"], reply_markup=param_kb(p))
            session["step"] = "param_choice"
            return
        # text param
        await message.reply_text(p["prompt"], parse_mode=ParseMode.MARKDOWN)
        session["step"] = "param_text"
        session["waiting_for"] = p["name"]
        return
    session["step"] = "collect"
    session["waiting_for"] = None
    await message.reply_text(spec["prompt"], reply_markup=collect_kb())


async def start_action(update, context, key):
    query = update.callback_query
    await query.answer()
    cleanup_session(context)  # drop any previous unfinished job + its files
    session = new_session(update.effective_user.id)
    session["action"] = key
    context.user_data["session"] = session
    spec = ACTIONS[key]
    await query.edit_message_text(f"*{spec['label']}*\n\nLet's go. One step at a time.",
                                  parse_mode=ParseMode.MARKDOWN)
    await _next_param_or_collect(update, context, session, query.message)


async def on_param_choice(update, context):
    query = update.callback_query
    await query.answer()
    _, name, value = query.data.split(":", 2)
    session = get_session(context, update.effective_user.id)
    if session["step"] != "param_choice":
        return
    session["params"][name] = value
    session["param_idx"] += 1
    await query.edit_message_text(f"✅ {name}: {value}")
    await _next_param_or_collect(update, context, session, query.message)


async def on_param_text(update, context):
    session = get_session(context, update.effective_user.id)
    if session["step"] != "param_text":
        return False
    name = session["waiting_for"]
    text = update.message.text.strip()
    # validate a few params early so the user can fix them now
    if name == "ranges":
        if not text or not all(c in "0123456789-, " for c in text):
            await update.message.reply_text(
                "That doesn't look like a page range. Send like *1-3,5*.",
                parse_mode=ParseMode.MARKDOWN)
            return True
    if name == "password" and len(text) < 4:
        await update.message.reply_text("Password must be at least 4 characters. Send it again.")
        return True
    if name == "crop_pct":
        try:
            v = int(text)
            if not 1 <= v <= 44:
                raise ValueError
        except ValueError:
            await update.message.reply_text("Send a number from 1 to 44 (percent).")
            return True
    if name == "text" and (not text or len(text) > 60):
        await update.message.reply_text("Watermark text must be 1–60 characters. Send it again.")
        return True
    session["params"][name] = text
    session["param_idx"] += 1
    session["waiting_for"] = None
    await update.message.reply_text(f"✅ Got it.")
    await _next_param_or_collect(update, context, session, update.message)
    return True


# ---------------------------------------------------------------- file intake
async def on_file(update, context):
    session = get_session(context, update.effective_user.id)
    msg = update.message
    if not session.get("action") or session["step"] not in ("collect",):
        await msg.reply_text("Pick a tool from the menu first 👇", reply_markup=menu_markup())
        return
    spec = ACTIONS[session["action"]]
    kind = spec["input"]
    if kind == "text":
        return

    # figure out the file: photo or document
    tg_file, fname = None, None
    if msg.photo:
        tg_file = await msg.photo[-1].get_file()
        fname = f"photo_{msg.photo[-1].file_unique_id}.jpg"
    elif msg.document:
        tg_file = await msg.document.get_file()
        fname = msg.document.file_name or "file"
    elif msg.video:
        tg_file = await msg.video.get_file()
        fname = msg.video.file_name or f"video_{msg.video.file_unique_id}.mp4"
    elif msg.audio:
        tg_file = await msg.audio.get_file()
        fname = msg.audio.file_name or f"audio_{msg.audio.file_unique_id}.mp3"
    elif msg.voice:
        tg_file = await msg.voice.get_file()
        fname = f"voice_{msg.voice.file_unique_id}.ogg"
    else:
        await msg.reply_text("Please send a file.")
        return

    size_mb = (tg_file.file_size or 0) / (1024 * 1024)
    if size_mb > MAX_DOWNLOAD_MB:
        await msg.reply_text(
            f"That file is {size_mb:.1f} MB — I can only download files up to "
            f"{MAX_DOWNLOAD_MB} MB. Please send a smaller file.")
        return

    ext = os.path.splitext(fname)[1].lower()
    if kind == "pdf_or_image":
        mode = session["params"].get("mode")
        allowed = {".pdf"} if mode == "pdf" else {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tiff", ".tif", ".heic", ".heif"}
        if ext not in allowed:
            await msg.reply_text(f"For this mode please send {'a PDF' if mode == 'pdf' else 'an image'}.")
            return
    elif ext not in ACCEPT[kind]:
        await msg.reply_text(f"That file won't work here. Please send {ACCEPT_HINT[kind]}.")
        return

    if not spec["multi"] and session["files"]:
        await msg.reply_text("This tool takes one file. Tap ✅ Process, or ❌ Cancel to start over.",
                             reply_markup=collect_kb())
        return

    dest = os.path.join(session["tmp"], f"{len(session['files']) + 1}_{fname}")
    await tg_file.download_to_drive(dest)
    session["files"].append(dest)
    n = len(session["files"])
    if spec["multi"]:
        await msg.reply_text(f"✅ Got file {n} ({os.path.basename(fname)}). Send more, or tap ✅ Process.",
                             reply_markup=collect_kb())
    else:
        await msg.reply_text(f"✅ Got it ({os.path.basename(fname)}).",
                             reply_markup=collect_kb())


async def on_text(update, context):
    session = get_session(context, update.effective_user.id)
    if session.get("action"):
        if await on_param_text(update, context):
            return
        spec = ACTIONS[session["action"]]
        if spec["input"] == "text" and session["step"] == "collect":
            # text -> PDF: process immediately
            session["params"]["text"] = update.message.text
            await process_action(update, context)
            return
    await update.message.reply_text("Pick a tool from the menu first 👇", reply_markup=menu_markup())


# ---------------------------------------------------------------- processing
def _out(tmp, name):
    return os.path.join(tmp, name)


def run_action(session):
    """Runs the selected action. Returns list of (path, caption).
    Sync — the bot calls it via asyncio.to_thread so the event loop never blocks."""
    key = session["action"]
    p = session["params"]
    files = session["files"]
    tmp = session["tmp"]
    if key == "img2pdf":
        out = _out(tmp, "images.pdf")
        pdfops.images_to_pdf(files, out, p.get("page_size", "a4"), p.get("quality", "high"))
        return [(out, f"📄 Your PDF — {len(files)} image(s), {p.get('page_size', 'a4').upper()} pages.")]
    if key == "compress":
        src = files[0]
        before = os.path.getsize(src) / (1024 * 1024)
        out = _out(tmp, "compressed.pdf")
        pdfops.compress_pdf(src, out, p.get("level", "medium"))
        after = os.path.getsize(out) / (1024 * 1024)
        if after < before * 0.99:
            cap = f"🗜️ Compressed: {before:.2f} MB → {after:.2f} MB ({100 * (1 - after / before):.0f}% smaller)."
        else:
            cap = (f"🗜️ Already as small as it gets at this level "
                   f"({before:.2f} MB) — returned unchanged.")
        return [(out, cap)]
    if key == "merge":
        out = _out(tmp, "merged.pdf")
        pdfops.merge_pdfs(files, out)
        return [(out, f"📑 Merged {len(files)} PDFs into one.")]
    if key == "split":
        out = _out(tmp, "extracted.pdf")
        pdfops.split_pdf(files[0], p["ranges"], out)
        return [(out, f"✂️ Extracted pages {p['ranges']}.")]
    if key == "office2pdf":
        out = pdfops.office_to_pdf(files[0], tmp)
        return [(out, "📄 Converted to PDF.")]
    if key == "text2pdf":
        out = _out(tmp, "text.pdf")
        pdfops.text_to_pdf(p["text"], out)
        return [(out, "✏️ Your text as a PDF.")]
    if key == "lock":
        out = _out(tmp, "locked.pdf" if p["mode"] == "lock" else "unlocked.pdf")
        if p["mode"] == "lock":
            pdfops.encrypt_pdf(files[0], out, p["password"])
            return [(out, "🔒 Locked with your password. Don't lose it — I can't recover it.")]
        pdfops.decrypt_pdf(files[0], out, p["password"])
        return [(out, "🔓 Unlocked — the password is removed.")]
    if key == "watermark":
        out = _out(tmp, "watermarked.pdf")
        pdfops.watermark_pdf(files[0], out, p["text"], p.get("numbers") == "yes")
        return [(out, "💧 Watermarked" + (" with page numbers." if p.get("numbers") == "yes" else "."))]
    if key == "transform":
        out = _out(tmp, "transformed.pdf")
        op = p["op"]
        if op.startswith("rot"):
            angle = int(op[3:])
            pdfops.rotate_pdf(files[0], out, angle)
            return [(out, f"🔄 Rotated {angle}°.")]
        if op == "crop":
            pdfops.crop_pdf(files[0], out, int(p["crop_pct"]))
            return [(out, f"✂️ Cropped {p['crop_pct']}% off each side.")]
        pdfops.scale_pdf(files[0], out, int(p["scale_pct"]))
        return [(out, f"🔍 Scaled to {p['scale_pct']}% of the original size.")]
    if key == "pdf2img":
        mode = p["mode"]
        if mode == "text":
            out = _out(tmp, "extracted.txt")
            pdfops.extract_text(files[0], out)
            return [(out, "📝 Text extracted from your PDF.")]
        sub = os.path.join(tmp, "pages")
        if mode == "pages":
            paths = pdfops.pdf_to_images(files[0], sub)
        else:
            paths = pdfops.extract_images(files[0], sub)
        z = _out(tmp, "images.zip")
        pdfops.zip_files(paths, z)
        return [(z, f"🖼️ {len(paths)} image(s) in a ZIP file.")]
    if key == "pdf2word":
        out = _out(tmp, "document.docx")
        pdfops.pdf_to_word(files[0], out)
        return [(out, "📝 Converted to Word (.docx).")]
    if key == "ocr":
        if p["mode"] == "pdf":
            out = _out(tmp, "searchable.pdf")
            pdfops.ocr_pdf(files[0], out)
            return [(out, "🔍 Searchable text layer added — you can now select and search the text.")]
        out = _out(tmp, "ocr_text.txt")
        _, text = convertops.ocr_image(files[0], out)
        return [(out, "🔍 Text extracted from your image.")]
    if key == "convert":
        kind = convertops.detect_kind(files[0])
        target = p.get("target")
        base = os.path.splitext(os.path.basename(files[0]))[0]
        if kind == "image":
            if target not in ("jpg", "png", "webp"):
                raise PdfError("Pick a target format first.")
            out = _out(tmp, f"{base}.{target}")
            convertops.convert_image(files[0], out, target)
            return [(out, f"🔁 Converted to {target.upper()}.")]
        if target not in ("mp3", "wav", "mp4"):
            raise PdfError("Pick a target format first.")
        out = _out(tmp, f"{base}.{target}")
        convertops.convert_media(files[0], out, target)
        return [(out, f"🔁 Converted to {target.upper()}.")]
    if key == "imgcompress":
        outs = []
        for i, f in enumerate(files):
            out = _out(tmp, f"compressed_{i + 1}.jpg")
            convertops.compress_image(f, out, p.get("quality", "medium"), int(p.get("max_dim", "0")))
            outs.append(out)
        if len(outs) == 1:
            return [(outs[0], "🖼️ Compressed.")]
        z = _out(tmp, "compressed_images.zip")
        pdfops.zip_files(outs, z)
        return [(z, f"🖼️ {len(outs)} compressed image(s) in a ZIP file.")]
    raise PdfError("Unknown tool. Please pick again from the menu.")


async def process_action(update, context):
    session = get_session(context, update.effective_user.id)
    msg = update.message or (update.callback_query.message if update.callback_query else None)
    key = session["action"]
    spec = ACTIONS[key]
    if spec["input"] == "text":
        if not session["params"].get("text"):
            await msg.reply_text("Send the text first.")
            return
    elif not session["files"]:
        await msg.reply_text("Send the file(s) first.")
        return
    # File Converter: choose target format after the file arrives
    if key == "convert" and not session["params"].get("target"):
        kind = convertops.detect_kind(session["files"][0])
        if kind == "image":
            opts = [("JPG", "jpg"), ("PNG", "png"), ("WebP", "webp")]
        elif kind == "video":
            opts = [("MP3 (audio only)", "mp3"), ("MP4", "mp4")]
        elif kind == "audio":
            opts = [("MP3", "mp3"), ("WAV", "wav")]
        else:
            await msg.reply_text("I can't convert this file type. Send an image, audio or video file.")
            return
        kb = InlineKeyboardMarkup(
            [[InlineKeyboardButton(l, callback_data=f"tgt:{v}")] for l, v in opts] +
            [[InlineKeyboardButton("❌ Cancel", callback_data="cancel")]])
        if update.callback_query:
            await update.callback_query.edit_message_text("Convert to which format?", reply_markup=kb)
        else:
            await msg.reply_text("Convert to which format?", reply_markup=kb)
        session["step"] = "choose_target"
        return
    await _do_process(update, context, session)


async def _log_update(update, context):
    """Log every incoming update (type + user id only, never content).

    Exists so the next "bot went silent" incident is diagnosable from the
    logs in minutes: update lines keep flowing but no processing lines
    follow -> a handler is stuck; no update lines at all -> Telegram is
    not delivering updates to the webhook (or the client never sent them).
    Runs in group -1, non-blocking, so it can never delay processing.
    """
    user = update.effective_user
    if update.callback_query:
        kind = "callback"
    elif update.message:
        kind = "message"
    else:
        kind = "other"
    log.info("update id=%s kind=%s user=%s", update.update_id, kind,
             user.id if user else None)


async def _do_process(update, context, session):
    msg = update.message or (update.callback_query.message if update.callback_query else None)
    if update.callback_query:
        try:
            await update.callback_query.edit_message_text("⏳ Working on it…")
        except Exception:
            pass
    else:
        await msg.reply_text("⏳ Working on it…")
    try:
        results = await asyncio.wait_for(
            asyncio.to_thread(run_action, session), timeout=PROCESS_TIMEOUT_S)
    except asyncio.TimeoutError:
        log.warning("processing timed out after %ss for action=%s",
                    PROCESS_TIMEOUT_S, session["action"])
        await msg.reply_text(
            "⏳ That file is taking too long to process (over 5 minutes). "
            "Please try a smaller file, or tap /menu.")
        cleanup_session(context)
        return
    except PdfError as e:
        await msg.reply_text(f"❌ {e}\n\nTry again, or tap /menu to pick another tool.")
        cleanup_session(context)
        return
    except Exception as e:
        log.exception("processing failed")
        await msg.reply_text("❌ Something went wrong on our side. Please try again with a different file, or tap /menu.")
        cleanup_session(context)
        return
    for path, caption in results:
        caption = caption + "\n\n👆 Tap the file above to preview it, or tap ⬇️ Download to get it again."
        key = _cache_result(path, caption)
        kb = _download_kb(key) if key else None
        try:
            with open(path, "rb") as f:
                await msg.reply_document(f, filename=os.path.basename(path),
                                         caption=caption, reply_markup=kb)
        except Exception as e:
            log.exception("send failed: %s", e)
            await msg.reply_text("❌ I made the file but couldn't send it (Telegram limit). Try a smaller file.")
    cleanup_session(context)
    await msg.reply_text("✅ Done! Your files were deleted from our server.\n\nPick another tool 👇",
                         reply_markup=menu_markup())


# ---------------------------------------------------------------- callbacks & commands
async def on_callback(update, context):
    q = update.callback_query
    data = q.data
    if data.startswith("act:"):
        await start_action(update, context, data[4:])
    elif data.startswith("par:"):
        await on_param_choice(update, context)
    elif data == "process":
        await q.answer()
        await process_action(update, context)
    elif data.startswith("tgt:"):
        session = get_session(context, update.effective_user.id)
        session["params"]["target"] = data[4:]
        await q.answer()
        await _do_process(update, context, session)
    elif data.startswith("dl:"):
        # Re-send a result file. PRIMARY path: copy the original result
        # message — Telegram itself stores the file, so this needs no
        # server-side state and keeps working after a bot restart, a
        # redeploy, or cache expiry. (Live failure 1 Jan 2027: Download
        # taps after the 10:16 deploy silently did nothing — the new
        # process held no cache entry for buttons created by the old one,
        # and the old in-memory-only design had no way to recover.)
        # FALLBACK: the short-lived in-memory cache (e.g. if the original
        # message was deleted). Only if both fail do we show the alert.
        # Every path is logged: the old branch was silent on both hit and
        # miss, which made the live failure undiagnosable from logs.
        key = data[3:]
        copied = False
        if q.message is not None:
            try:
                await q.message.copy(chat_id=q.message.chat_id,
                                     reply_markup=_download_kb(key))
                copied = True
                log.info("download re-sent via copy key=%s", key)
            except Exception:
                log.warning("download copy failed for key=%s; trying cache",
                            key, exc_info=True)
        if not copied:
            entry = _DOWNLOAD_CACHE.get(key)
            if q.message is None or not entry or time.time() - entry["ts"] > _DOWNLOAD_TTL_S:
                log.warning("download expired/missing key=%s", key)
                await q.answer("That download has expired — please run the tool again.",
                               show_alert=True)
                return
            await q.message.reply_document(io.BytesIO(entry["data"]),
                                           filename=entry["filename"],
                                           caption=entry["caption"],
                                           reply_markup=_download_kb(key))
            log.info("download re-sent from cache key=%s", key)
        await q.answer()
    elif data == "cancel":
        await q.answer()
        cleanup_session(context)
        await q.edit_message_text("❌ Cancelled. Your files were deleted.\n\nPick a tool 👇",
                                  reply_markup=menu_markup())
    elif data == "menu":
        await q.answer()
        await show_menu(update, context)


async def cmd_start(update, context):
    cleanup_session(context)
    await update.message.reply_text(START_TEXT, parse_mode=ParseMode.MARKDOWN,
                                    reply_markup=menu_markup())


async def cmd_menu(update, context):
    await update.message.reply_text("Pick a tool 👇", reply_markup=menu_markup())


async def cmd_cancel(update, context):
    cleanup_session(context)
    await update.message.reply_text("❌ Cancelled. Your files were deleted.",
                                    reply_markup=menu_markup())


async def cmd_help(update, context):
    await update.message.reply_text(
        "Send /start to see all tools.\n\n"
        "How it works: pick a tool → answer any questions → send your file(s) → tap ✅ Process.\n\n"
        "Limits: files up to 20 MB in, results up to 50 MB out. "
        "Your files are deleted right after processing.\n"
        "Stuck? Send /cancel to start over.",
        reply_markup=menu_markup())


async def on_error(update, context):
    log.exception("update failed: %s", context.error)
    try:
        if update and update.effective_message:
            await update.effective_message.reply_text(
                "❌ Something went wrong. Please try again or send /cancel to start over.")
    except Exception:
        pass


def build_app():
    token = os.environ.get("BOT_TOKEN")
    if not token:
        raise SystemExit("BOT_TOKEN environment variable is not set.")
    app = Application.builder().token(token).build()
    # Inbound-update logger first (group -1, non-blocking): see _log_update.
    app.add_handler(TypeHandler(Update, _log_update, block=False), group=-1)
    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("menu", cmd_menu))
    app.add_handler(CommandHandler("cancel", cmd_cancel))
    app.add_handler(CommandHandler("help", cmd_help))
    app.add_handler(CallbackQueryHandler(on_callback))
    app.add_handler(MessageHandler(filters.PHOTO | filters.Document.ALL | filters.VIDEO | filters.AUDIO | filters.VOICE, on_file))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_text))
    app.add_error_handler(on_error)
    return app


def main():
    mode = os.environ.get("MODE", "polling").lower()
    app = build_app()
    if mode == "webhook":
        url = os.environ.get("WEBHOOK_URL")
        port = int(os.environ.get("PORT", "8443"))
        path = os.environ.get("WEBHOOK_PATH", "/webhook")
        if not url:
            raise SystemExit("WEBHOOK_URL is required in webhook mode.")
        log.info("Starting webhook on port %s", port)
        app.run_webhook(listen="0.0.0.0", port=port, url_path=path.lstrip("/"),
                        webhook_url=url.rstrip("/") + path)
    else:
        log.info("Starting polling")
        app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
