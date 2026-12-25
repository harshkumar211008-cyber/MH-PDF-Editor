# MH PDF Editor 6.28.0 · Phase 1 baseline

This inventory covers user-facing workflows. **Working** means the listed examples passed, **Partial** means limited coverage or a known limitation, **Broken** requires a reproduced failure, and **Untested** means no direct result. Baseline results are separate from later regression fixes.

## Architecture

- Windows desktop, Python 3.11, PySide6 widgets, PyMuPDF, local OCR and pyHanko. The project uses unittest, QtTest, PyInstaller and PowerShell. No GitHub remote.
- Loading flows from main.Window.open_path through read_file to document.open_pdf or convert.to_pdf. A separate session owns each open document.
- Rendering uses canvas.render and tiled display lists, with limits on pixel counts and scale. Canvas handles interaction and page coordinates.
- Window.change calls Document.change to record a snapshot and roll back failures. paragraphs, lettering, objects, pictures, reading and scanlines handle edits.
- Window.save manages the destination, conflicts, backups and recovery state. document.write_copy writes a temporary copy, checks page count and encryption, then replaces the destination. This protects against incomplete writes, but same-path Save As needs a dedicated conflict test.

## Feature inventory

| Task | Status | Evidence or limitation |
|---|---|---|
| Open, create, page setup, tabs, reopen, recent pages, cancellation | Working | easy, workflow, editor |
| Rendering, scrolling, zoom, fit, page navigation, two-page and book views | Working | edit_flow, spread, view, frame |
| Ribbon, dark mode, search for tools, help, file menu | Working | frame, workflow, easy |
| Search, whole words, case, replace one/all, advanced search, comments, local bookmarks and form values | Working | paragraphs, frame |
| Type, move, delete, resize and restyle text, font matching, paragraph reflow | Working | easy, lettering, paragraphs, objects, edit_flow |
| Hindi and other joined scripts | Working | hindi, reading, headers on generated examples |
| OCR, scan editing, mixed photos, rotation, deskew and OCR review | Partial | reading, upright, edit_flow, ocr_review. Small header words previously merged on a generated scan. |
| Image import, replacement, movement, deletion, rotation restrictions | Partial | image_import, pictures. Some turned pictures are intentionally refused. |
| Highlight, underline, strike, notes, review and links | Partial | marks, objects, workflow. Separate underline and strike UI paths not independently verified. |
| Ink, lines, arrows, boxes, ovals, ticks, whiteout, stamps, photo and drawn signatures | Working | objects, easy, marks, photo, protect |
| QR codes and barcodes | Working | fill_list |
| Snapshot and clipboard interoperability with other apps | Partial | attached covers snapshots. No real clipboard changes during QA |
| Page order, rotation, insertion, duplication, removal, extraction, combining and splitting | Partial | steady, parts, editor, workflow. Deterministic mixed-size round trip pending. |
| Crop tool, metadata properties and full-screen toggle | Untested | Cropped input and metadata checks do not prove each command |
| Page size, headers, footers, page numbers, watermarks, bookmarks | Working | parts, headers, private, bookmarks |
| Compare text, graphics, links, notes and signed files | Working | trust |
| Automatic fields, text and checkbox fields, dropdowns, field editing, filling, batch fill and flatten | Working | autoform, workflow, scanform, fill_list |
| Passwords, permission limits, unlock, private details and redaction | Working | protect, private, easy |
| Certificate signatures, tampering, expiry, trust and batch reports | Working | verify, trust for generated certificates |
| Hardware tokens, live revocation and external signing infrastructure | Untested | No external signers or services used |
| Save, Save As, backups and recovery | Partial | easy, steady. Same-path conflict scenario pending. |
| Undo, redo and rollback | Partial | editor, steady. Fixed long history sequence pending. |
| Word, Excel, presentations, web, text, CSV, Markdown, pictures, table export and batch conversion | Working | convert, table_export, editor, protect |
| Compression, archive copies, attachment list and safe handling | Working | selfcheck, archive, attached |
| Read-aloud, follow selection, page turns, voice settings | Partial | aloud. Actual speaker quality and every installed voice not verified. |
| Print range, scale, grayscale, booklet, copies and PDF output | Working | print, workflow |
| Physical printer and scanner | Untested | Generated files and print-to-PDF only |
| Invalid files, malformed PDFs, empty input and large documents | Partial | photo and convert cover damaged inputs. Dedicated PDF stress checks pending. |

Baseline run: 423 passed, 0 failed, 0 skipped. [Summary](test_reports/20261225-131152-885034/summary.json)
