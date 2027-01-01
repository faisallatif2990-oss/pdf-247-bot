# PDF 247 Telegram bot — Docker image for Railway (and any Docker host).
#
# Railway auto-detects a Dockerfile in the repo root and builds with it.
# This exists because Railway's default Railpack build installs NO system
# packages, so Compress PDF (Ghostscript), Office -> PDF (LibreOffice) and
# OCR (Tesseract) all failed live with "not installed" errors.
# System package list mirrors the repo's `aptfile` (used by Render).
#
# Runtime env (set in Railway, never in this file):
#   BOT_TOKEN, MODE=webhook, WEBHOOK_URL=https://<railway-domain>
# Railway injects $PORT; bot.py reads it (default 8443).

FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# System tools the bot shells out to (same list as `aptfile`):
#   ghostscript      -> gs, Compress PDF
#   libreoffice-*    -> soffice, Office -> PDF (docx/xlsx/pptx)
#   tesseract-ocr    -> tesseract, OCR (image -> text and ocrmypdf)
#   ffmpeg           -> media conversion (File Converter)
#   fonts-*          -> LibreOffice needs real fonts to render Office docs
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        ghostscript \
        libreoffice-writer \
        libreoffice-calc \
        libreoffice-impress \
        tesseract-ocr \
        tesseract-ocr-eng \
        ffmpeg \
        fonts-liberation \
        fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY bot.py pdfops.py convertops.py ./

CMD ["python", "bot.py"]
