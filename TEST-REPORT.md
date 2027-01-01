# PDF Bot — Test Report

Tested with real files, end to end, through the same `run_action()` code path the Telegram handlers call, plus mocked-Telegram handler tests.
Date: 2027-01-01. Python 3.12.3. Tesseract, Ghostscript, LibreOffice, ffmpeg present.

## Summary: 49/49 PASS, 0 FAIL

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
| 24 | 10a. PDF -> page images | **PASS** | ZIP holds 3 PNGs (expected 3) |
| 25 | 10b. PDF -> extract text | **PASS** | extracted 406 chars, sample text present=True |
| 26 | 10c. PDF -> embedded images | **PASS** | ZIP holds 1 embedded image(s) |
| 27 | 11. PDF -> Word (.docx) | **PASS** | docx opens, 11 paragraphs, sample text present=True |
| 28 | 12a. OCR — searchable layer on scan | **PASS** | 1 page, searchable text found=True |
| 29 | 12b. OCR — image -> text | **PASS** | extracted: 'HELLO OCR WORLD 12345\n\nThe quick brown fox jumps over the lazy |\n' |
| 30 | 13. Convert (WebP -> PNG) | **PASS** | output 1.8 KB |
| 31 | 13. Convert (JPG -> WebP) | **PASS** | output 2.0 KB |
| 32 | 13. Convert (Video -> MP3) | **PASS** | output 9.0 KB |
| 33 | 13. Convert (Audio MP3 -> WAV) | **PASS** | output 172.3 KB |
| 34 | 13. Convert (Video -> MP4 re-encode) | **PASS** | output 29.6 KB |
| 35 | 13. Convert (HEIC -> JPG) | **PASS** | output 2.5 KB |
| 36 | 14. Compress images (high/orig) | **PASS** | 2 images -> ZIP with 2 files, 3 KB |
| 37 | 14. Compress images (medium/1280) | **PASS** | 2 images -> ZIP with 2 files, 2 KB |
| 38 | 14. Compress images (low/800) | **PASS** | 2 images -> ZIP with 2 files, 2 KB |
| 39 | E1. Corrupt PDF rejected cleanly | **PASS** | clean error: That file is not a valid PDF (or it is corrupt). Please send a working PDF file. |
| 40 | E2. Out-of-range pages rejected | **PASS** | clean error: Pages 9-12 are outside this PDF (it has 3 pages). |
| 41 | E3. Merge with 1 file rejected | **PASS** | clean error: Send at least 2 PDFs to merge. |
| 42 | H1. /start shows menu | **PASS** | /start replied; menu has 14 tools in order: 🖼️ Images → PDF, 🗜️ Compress PDF, 📑 Merge PDFs … |
| 43 | H2. Handler flow: Compress PDF end-to-end | **PASS** | bot sent 1 document(s) back; session cleaned=True |
| 44 | H3. Handler rejects wrong file type | **PASS** | reply: That file won't work here. Please send a PDF file. |
| 45 | H4. Handler rejects oversized file (>20 MB) | **PASS** | reply: That file is 25.0 MB — I can only download files up to 20 MB. Please send a smaller file. |
| 46 | H5. Handler flow: Text -> PDF | **PASS** | bot sent 1 document(s) back |
| 47 | H6. Download button re-sends the result | **PASS** | caption hint=True, re-sent same file=True, button re-attached=True |
| 48 | H7a. Unknown download key shows an alert | **PASS** | answered=True, alert=True, text='That download has expired — please run the tool again.' |
| 49 | H7b. Aged-out download entry shows an alert | **PASS** | answered=True, alert=True, text='That download has expired — please run the tool again.' |

## Notes
- Menu order in the bot follows the owner-decided order (Images → PDF first).
- Files are deleted from the server after processing (session tmp dirs removed in cleanup_session).
- Telegram size limits enforced: 20 MB download, 50 MB upload.
