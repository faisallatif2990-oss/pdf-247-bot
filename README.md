# PDF 247 — Telegram bot

Free Telegram bot: every PDF job in one place, no daily limit, no watermarks.
Global audience, English UI. Live since 1 January 2027.

## Try it

- **Bot:** https://t.me/pdf247bot — open it in Telegram, send a file, pick a tool.
- **Landing page:** https://faisallatif2990-oss.github.io/pdf-247-bot/
- **Live test, 1 Jan 2027:** a real PDF compressed 94% smaller.

## The 14 tools (menu order is owner-decided, most-demanded first)
1. 🖼️ Images → PDF — batch, A4 or photo size, quality setting
2. 🗜️ Compress PDF — 3 levels, Ghostscript (never returns a bigger file)
3. 📑 Merge PDFs
4. ✂️ Split / Extract Pages — ranges like `1-3,5`
5. 📄 Office → PDF — Word / Excel / PowerPoint via LibreOffice headless
6. ✏️ Text → PDF
7. 🔒 Lock / Unlock PDF — password
8. 💧 Watermark + Page Numbers
9. 🔄 Rotate / Crop / Scale
10. 🖼️ PDF → Images / Text — pages as PNG, text as .txt, embedded images
11. 📝 PDF → Word (.docx) — the gap no top-3 bot does
12. 🔍 OCR — searchable text layer on scans, image → text
13. 🔁 File Converter — HEIC/WebP → JPG, video → MP3, audio/video swaps
14. 🖼️ Compress / Resize Images

## Rules the bot lives by
- **Limits:** files up to 20 MB in, results up to 50 MB out (Telegram's own limits), with a clear error when a file is too big.
- **Privacy:** every user file is deleted from the server right after processing. File contents are never logged.
- **No fakes:** no stubs, no "coming soon". A broken function is reported, not hidden.

## Run
```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
BOT_TOKEN=<token from BotFather> .venv/bin/python bot.py   # polling (local test)
```
System tools required: `tesseract-ocr`, `ghostscript`, `libreoffice`, `ffmpeg`.

## Test
```bash
.venv/bin/python run_tests.py   # builds real fixtures, tests every function, writes TEST-REPORT.md
```

## Deploy
Live on Railway — https://pdf-247-bot-production.up.railway.app. See [DEPLOY.md](DEPLOY.md) for the deploy process.
