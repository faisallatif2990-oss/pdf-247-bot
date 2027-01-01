# Deploy — Telegram Documents Bot

**Status: code complete and tested (49/49 PASS, see TEST-REPORT.md). Deployed on Railway from this repo.**

## 2027-01-01 fix — Railway Dockerfile (live sweep found 3 tools broken)
A live sweep on 1 Jan 2027 (11/14 PASS) found Compress PDF, Office → PDF and OCR all failing on Railway: Railway's default Railpack build installs no system packages, so Ghostscript, LibreOffice and Tesseract were missing. Fix: a `Dockerfile` in the repo root installs ghostscript, libreoffice-writer/calc/impress, tesseract-ocr (+eng), ffmpeg and fonts on `python:3.12-slim`, then `pip install -r requirements.txt`, then `python bot.py` in webhook mode (`MODE`, `WEBHOOK_URL`, `BOT_TOKEN`, `$PORT` all come from Railway env vars). Railway auto-detects the Dockerfile. `.dockerignore` keeps `.env` (the token) and local helper scripts out of the image. Also fixed in the same change: an inline "⬇️ Download" button under every result file (re-sends from a 15-minute in-memory cache, same button re-attached) plus a "tap the file to preview" caption line; `import fitz` replaced with `import pymupdf` (deprecation warning seen in live logs). Tests: 49/49 PASS locally with the real system tools, including the 3 fixed paths and 3 new Download-button tests (H6, H7a, H7b). Live retest of the 3 tools + Download button still needed after Railway redeploys.

## What you need first
1. **Bot token from BotFather** — the name round is still running separately. Once the name is picked: in Telegram, open @BotFather → `/newbot` → display name + username (must end in `bot`) → BotFather replies with the token. The token goes in as an environment variable only — never in code, never in a screenshot.
2. **A GitHub account** (free) — the code lives in a repo so Render can pull it.
3. **A Render account** (free, no card) — https://render.com

## Deploy on Render Free (recommended, no card)
1. Push this folder to a GitHub repo (all files, including `render.yaml` and `aptfile`).
2. Render dashboard → **New + → Web Service** → connect the repo.
3. Render reads `render.yaml` automatically: Python, `pip install -r requirements.txt`, start command runs the bot in webhook mode.
4. **Environment variables** (Render → Environment):
   - `BOT_TOKEN` = the token from BotFather (secret — paste it here, nowhere else)
   - `MODE` = `webhook`
   - `WEBHOOK_URL` = `https://<your-service-name>.onrender.com` (your real Render URL)
5. Deploy. On first start the bot registers its webhook with Telegram itself — no manual step.
6. Open the bot in Telegram and send `/start`. You should see the 14-tool menu.

## Keep-alive (free tier sleeps)
Render Free spins the service down after 15 minutes with no traffic. The first user after a quiet spell waits ~1 minute while it wakes.
Workaround (free): create a free **UptimeRobot** account, add an HTTP(S) monitor for `https://<your-service-name>.onrender.com/` every 5 minutes. The ping keeps the service warm. (A GET to the webhook URL returns an error code but still wakes the instance — that is enough.)

## Alternative: Railway Free
Railway gives $5 of usage credits/month, no card. Same steps: connect repo, set `BOT_TOKEN`, `MODE=webhook`, `WEBHOOK_URL=https://<railway-domain>`. Railway free services also sleep after 5–10 minutes idle — same UptimeRobot trick applies.

## Run locally (polling — for testing only)
```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
# system tools needed: tesseract-ocr, ghostscript, libreoffice, ffmpeg
BOT_TOKEN=<your token> .venv/bin/python bot.py
```
Polling needs no public URL. Do **not** run polling and webhook at the same time for one bot — Telegram delivers updates to only one.

## Honest limits of the free tier
- **512 MB RAM / 0.1 CPU (Render Free).** LibreOffice (Office → PDF) is the heaviest dependency — hundreds of MB. A big .xlsx/.pptx conversion can be slow or run out of memory on the free tier. If Office → PDF fails on Render Free, the fix is a paid instance (from ~$7/month) — there is no free-tier code fix.
- **OCR is CPU-heavy.** `ocrmypdf` + Tesseract on a 0.1 CPU is slow: a 10-page scan can take minutes. It works, it is just slow. Same applies to big video conversions (ffmpeg).
- **No persistent disk on free tier.** Not a problem: the bot deletes every user file right after processing anyway.
- **Telegram's own limits (not ours):** bots download ≤ 20 MB, upload ≤ 50 MB. The bot enforces this with a clear error message.
- **Free tiers change without notice** (Render cut free bandwidth 100 GB → 5 GB in Apr 2026; Koyeb's free tier effectively closed to new users in 2026). Re-check the host's free-tier page before deploying.

## Files in this folder
- `bot.py` — Telegram handlers, menu (owner-decided order), session flow, cleanup.
- `pdfops.py` — all 10 PDF functions.
- `convertops.py` — file conversion, OCR image → text, image compression.
- `run_tests.py` — end-to-end test harness (real files, real code paths).
- `TEST-REPORT.md` — per-function PASS/FAIL with evidence.
- `requirements.txt`, `render.yaml`, `aptfile` — deploy config.
- `tests/` — fixtures + work dirs used by the test harness.

## Railway start-command fix (1 Jan ~06:57 PKT)
- Deploy of commit 4178abc FAILED at container creation: Railway's service-level Start Command was `MODE=webhook WEBHOOK_URL=... python bot.py`, and Railway treated `MODE=webhook` as the executable name ("The executable `MODE=webhook` could not be found"). The Docker build itself succeeded.
- Fix: `railway.json` in the repo root sets `deploy.startCommand` to `python bot.py`. MODE, WEBHOOK_URL and BOT_TOKEN are already Railway service variables, so no env assignment belongs in the start command. The Dockerfile CMD is also `python bot.py`.
- If a future deploy fails the same way, the dashboard start command (Settings > Deploy) must be changed to `python bot.py` directly.
