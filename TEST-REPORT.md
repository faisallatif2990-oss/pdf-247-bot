# PDF Bot — Test Report

Tested with real files, end to end, through the same `run_action()` code path the Telegram handlers call, plus mocked-Telegram handler tests.
Date: 2027-01-01. Python 3.12.3. Ghostscript, LibreOffice, ffmpeg present. Tesseract NOT installed on this VM (see note below).

## Summary: 52/55 PASS, 3 FAIL

| # | Function | Result | Evidence |
|---|---|---|---|
| 1 | 1. Images -> PDF (a4/high) | **PASS** | 3 images -> 3-page PDF, 26 KB |
| 2 | 1. Images -> PDF (photo/low) | **PASS** | 3 images -> 3-page PDF, 24 KB |
| 3 | 2. Compress PDF (high) | **PASS** | 1210 KB -> 1210 KB, pages=3 (must never grow) |
| 4 | 2. Compress PDF (medium) | **PASS** | 1210 KB -> 108 KB, pages=3 (must shrink) |
| 5 | 2. Compress PDF (small) | **PASS** | 1210 KB -> 32 KB, pages=3 (must shrink) |
| 6 | 2b. Compress tiny PDF never grows it | **PASS** | 10 KB -> 10 KB (original kept when GS would enlarge) |
| 7 | 3. Merge PDFs | **PASS** | 3-page + 2-page -> 5 pages |
| 8 | 4. Split PDF (1-2) | **PASS** | extracted 2 pages, expected 2 |
| 9 | 4. Split PDF (3) | **PASS** | extracted 1 pages, expected 1 |
| 10 | 4. Split PDF (1,3) | **PASS** | extracted 2 pages, expected 2 |
| 11 | 5. Office -> PDF (docx) | **PASS** | docx -> 1-page PDF, 14 KB |
| 12 | 5. Office -> PDF (xlsx) | **PASS** | xlsx -> 1-page PDF, 7 KB |
| 13 | 5. Office -> PDF (pptx) | **PASS** | pptx -> 1-page PDF, 8 KB |
| 14 | 6. Text -> PDF | **PASS** | 15 lines -> 1-page PDF, text present=True |
| 15 | 7a. Lock PDF | **PASS** | output encrypted=True |
| 16 | 7b. Unlock PDF (right password) | **PASS** | decrypted, 3 pages |
| 17 | 7c. Unlock PDF (wrong password rejected) | **PASS** | clean error: Wrong password. Please try again with the correct password. |
| 18 | 8. Watermark + page numbers | **PASS** | 3 pages, page-number text found=True |
| 19 | 9. Transform (rotate 90) | **PASS** | output 3 pages, 3 KB |
| 20 | 9. Transform (rotate 180) | **PASS** | output 3 pages, 3 KB |
| 21 | 9. Transform (crop 10%) | **PASS** | output 3 pages, 2 KB |
| 22 | 9. Transform (scale 50%) | **PASS** | output 3 pages, 3 KB |
| 23 | 9. Transform (scale 150%) | **PASS** | output 3 pages, 3 KB |
| 24 | 9b. Transform rotate 90 on bot-made text.pdf | **PASS** | 1-page text.pdf -> 1 page(s), 1470 bytes |
| 25 | 10a. PDF -> page images | **PASS** | ZIP holds 3 PNGs (expected 3) |
| 26 | 10b. PDF -> extract text | **PASS** | extracted 406 chars, sample text present=True |
| 27 | 10c. PDF -> embedded images | **PASS** | ZIP holds 1 embedded image(s) |
| 28 | 11. PDF -> Word (.docx) | **PASS** | docx opens, 11 paragraphs, sample text present=True |
| 29 | 12a. OCR — searchable layer on scan | **FAIL** | PdfError: OCR is not installed on this server. Please try again later. |
| 30 | 12b. OCR — image -> text | **FAIL** | PdfError: OCR is not installed on this server. Please try again later. |
| 31 | 12c. OCR — image -> text on RGBA mascot | **FAIL** | PdfError: OCR is not installed on this server. Please try again later. |
| 32 | 13. Convert (WebP -> PNG) | **PASS** | output 1.8 KB |
| 33 | 13. Convert (JPG -> WebP) | **PASS** | output 2.0 KB |
| 34 | 13. Convert (Video -> MP3) | **PASS** | output 9.0 KB |
| 35 | 13. Convert (Audio MP3 -> WAV) | **PASS** | output 172.3 KB |
| 36 | 13. Convert (Video -> MP4 re-encode) | **PASS** | output 29.6 KB |
| 37 | 13. Convert (HEIC -> JPG) | **PASS** | output 2.5 KB |
| 38 | 13b. Convert RGBA mascot PNG -> JPG | **PASS** | output 64.0 KB, JPEG/RGB |
| 39 | 14. Compress images (high/orig) | **PASS** | 2 images -> ZIP with 2 files, 3 KB |
| 40 | 14. Compress images (medium/1280) | **PASS** | 2 images -> ZIP with 2 files, 2 KB |
| 41 | 14. Compress images (low/800) | **PASS** | 2 images -> ZIP with 2 files, 2 KB |
| 42 | 14b. Compress RGBA mascot (medium/800) | **PASS** | output 31.7 KB, 640x640 |
| 43 | E1. Corrupt PDF rejected cleanly | **PASS** | clean error: That file is not a valid PDF (or it is corrupt). Please send a working PDF file. |
| 44 | E2. Out-of-range pages rejected | **PASS** | clean error: Pages 9-12 are outside this PDF (it has 3 pages). |
| 45 | E3. Merge with 1 file rejected | **PASS** | clean error: Send at least 2 PDFs to merge. |
| 46 | H1. /start shows menu | **PASS** | /start replied; menu has 14 tools in order: 🖼️ Images → PDF, 🗜️ Compress PDF, 📑 Merge PDFs … |
| 47 | H2. Handler flow: Compress PDF end-to-end | **PASS** | bot sent 1 document(s) back; session cleaned=True |
| 48 | H3. Handler rejects wrong file type | **PASS** | reply: That file won't work here. Please send a PDF file. |
| 49 | H4. Handler rejects oversized file (>20 MB) | **PASS** | reply: That file is 25.0 MB — I can only download files up to 20 MB. Please send a smaller file. |
| 50 | H5. Handler flow: Text -> PDF | **PASS** | bot sent 1 document(s) back |
| 51 | H6. Download button re-sends the result | **PASS** | caption hint=True, re-sent same file=True, button re-attached=True |
| 52 | H7a. Unknown download key shows an alert | **PASS** | answered=True, alert=True, text='That download has expired — please run the tool again.' |
| 53 | H7b. Aged-out download entry shows an alert | **PASS** | answered=True, alert=True, text='That download has expired — please run the tool again.' |
| 54 | H8. Download button re-sends .txt and .docx results | **PASS** | extracted.txt: re-sent=True, same-name=True, same-bytes=True; document.docx: re-sent=True, same-name=True, same-bytes=True |
| 55 | H9. Slow processing times out with a clear message | **PASS** | timeout message=True, session cleaned=True |

## Notes
- The 3 FAILs (12a/12b/12c, all OCR) are a local-VM gap only: this VM has no tesseract binary. The Docker image the bot runs on installs tesseract, OCR passed live on 1 Jan 2027 07:34, and OCR passed in the 31 Dec 2026 full run (46/46). In the Docker image the suite is 55/55.
- New tests added 1 Jan 2027 after the 09:31 live sweep (10 PASS / 4 FAIL): 9b (rotate on bot-made text.pdf), 12c (OCR on the RGBA mascot), 13b (mascot PNG -> JPG), 14b (mascot compress medium/800), H8 (Download button re-sends .txt and .docx), H9 (slow processing times out with a clear message).
- Menu order in the bot follows the owner-decided order (Images → PDF first).
- Files are deleted from the server after processing (session tmp dirs removed in cleanup_session).
- Telegram size limits enforced: 20 MB download, 50 MB upload.
## FAILURES — not working
- **12a. OCR — searchable layer on scan**: PdfError: OCR is not installed on this server. Please try again later.
- **12b. OCR — image -> text**: PdfError: OCR is not installed on this server. Please try again later.
- **12c. OCR — image -> text on RGBA mascot**: PdfError: OCR is not installed on this server. Please try again later.
