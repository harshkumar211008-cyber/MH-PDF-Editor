# MH PDF Editor 6.29.0 • Windows QA

Branch `qa/everyday-roundtrip` started from the local 6.28.0 snapshot. The [baseline inventory](QA-BASELINE.md) covers the 423-test starting point, architecture and current coverage gaps. Only synthetic files were used. No GitHub repository or remote was configured. No remote push or CI workflow was created.

## Reproduced problems

| Severity | Problem | Root cause and resolution | Regression |
|---|---|---|---|
| Critical | Save As could replace a newer copy after an outside edit without the editor's conflict check. | The destination picker always selected the new-file branch. A resolved path matching the current file now receives the usual external-change check. Declining leaves the new disk content and the unsaved draft intact. | test_easy.test_save_as_current_path_respects_outside_changes |
| High | Save As could overwrite a signed source without the signature warning. | Same branch error. The current destination now triggers the signature warning even after using the file picker. | test_trust.test_save_as_current_signed_path_warns |
| Low | Pyflakes reported 25 unused imports or assignments. | Removed unused names and retained the underlying test actions. | Full lint and regression run |

The two failing tests stubbed the destination picker to return the existing path and declined any application warning. Both reproduced the missing application-level check before the fix and passed afterward. The tests do not claim that the native Windows picker never shows its own overwrite prompt. Save normally still writes to the current file. Use **Ctrl+Shift+S** and a different name to keep the original.

## Verification

- Baseline app self-test and 423 cases passed. Both conflict regressions failed before the patch, then passed. The one-command QA run passed 430 tests. The production suite also includes the subsequent crop, markup and properties test.
- The mixed fixture exercises an actual hidden editor window, an edit, Save As, independent reopening, and an unchanged source byte check. Compared page dimensions, rotations, text, fonts, sizes, origins, bounding boxes, note content and types, annotation geometry and 96 dpi page image digests. PDFium independently parsed and rendered the three pages and verified the added text. This is independent reader coverage, not a formal PDF conformance certificate. The separate archive tests use veraPDF.
- Fifty edits were undone and redone. Extracting, reordering, merging and reopening matched the expected rendered pages. Invalid and empty inputs and cancelled saves kept the active unsaved draft. The additional window test exercised underline, strikeout, crop, undo/redo, metadata, and Save As.
- On the 128-page synthetic UI case, open took 0.042 s, search including debounce 0.471 s and Save As 0.029 s. Sampled process RSS rose from 138.7 to 171.9 MiB. This is a sampled maximum, not the OS peak.
- A separate 1,024-page text file (379,045 bytes) took 0.005 s to open and 0.179 s to scan using the search engine. Rendering three pages, rotating the last and saving took 0.217 s. Reopening preserved all pages and the final text. Windows reported 76.5 MiB peak working set for this separate process. These are single runs on this PC. High-resolution gigabyte scans were not benchmarked.
- Fixtures are in [Synthetic-fixtures.zip](../analysis/qa-629/Synthetic-fixtures.zip). The password is `qa-only-629`. EMPTY and CORRUPT are intentionally invalid.

## Security and limitations

- Reviewed opening and saving, filename cleaning, attachment restrictions, link activation, script handling in conversion, local certificate verification and source patterns for network calls and embedded credentials. No obvious upload path or embedded production credential appeared in that review. The exposed-key check was a source-pattern review, not a full secret scan.
- Script, data, local-file and launch links did not call the desktop launcher. Declining an HTTPS link also prevented opening it. On an isolated generated PDF with a harmless metadata marker in a JavaScript open action, the subject did not change. The test intercepted desktop launches and Python networking events during open, render and Save As. It observed neither. This does not monitor every native dependency or external process.
- **Save As retained the PDF open action.** Treat copied files as still containing original active content. No claim of sanitization. Attachment restrictions are not a malware scanner. External converters and certificate services were not independently security-audited.
- No physical printing, scanner, hardware token, live certificate revocation, or listening quality check. Small OCR headers may merge words. The OCR engine reported existing configuration warnings. A signing dependency warned about future DSA removal. PyMuPDF used annotation bounds for highlights. These warnings did not fail the checks.
- No new product feature was selected. The changes cover save safety, QA, dependency documentation and isolated build storage. No stack replacement, paid service or new large dependency was introduced.

## Commands for this PC

```powershell
Set-Location -LiteralPath 'D:\MH PDF Editor\source-4.0'
& '..\.venv\Scripts\python.exe' main.py
& '.\qa.ps1'
```

Run each line separately. The app command runs the source editor. The QA command checks installed packages, runs Pyflakes and executes every test group with a 180-second limit per group. QA uses the pre-existing test tools in the project analysis folder. The production command is `& '.\build.ps1'` for a new version only. It protects existing version folders.

## Final production test run

431 passed, 0 failed, 0 skipped across 37 groups. [Summary](test_reports/20261225-132321-270628/summary.json).

| Group | Passed | Seconds |
|---|---:|---:|
| [test_aloud.py](test_reports/20261225-132321-270628/test_aloud.log) | 23 | 44.89 |
| [test_archive.py](test_reports/20261225-132321-270628/test_archive.log) | 9 | 12.58 |
| [test_attached.py](test_reports/20261225-132321-270628/test_attached.log) | 19 | 10.34 |
| [test_autoform.py](test_reports/20261225-132321-270628/test_autoform.log) | 8 | 7.47 |
| [test_bookmarks.py](test_reports/20261225-132321-270628/test_bookmarks.log) | 3 | 2.33 |
| [test_convert.py](test_reports/20261225-132321-270628/test_convert.log) | 14 | 47.86 |
| [test_easy.py](test_reports/20261225-132321-270628/test_easy.log) | 24 | 26.05 |
| [test_edit_flow.py](test_reports/20261225-132321-270628/test_edit_flow.log) | 16 | 43.05 |
| [test_editor.py](test_reports/20261225-132321-270628/test_editor.log) | 10 | 36.16 |
| [test_fill_list.py](test_reports/20261225-132321-270628/test_fill_list.log) | 10 | 9.59 |
| [test_frame.py](test_reports/20261225-132321-270628/test_frame.log) | 21 | 15.56 |
| [test_headers.py](test_reports/20261225-132321-270628/test_headers.log) | 7 | 2.44 |
| [test_hindi.py](test_reports/20261225-132321-270628/test_hindi.log) | 9 | 20.34 |
| [test_image_import.py](test_reports/20261225-132321-270628/test_image_import.log) | 3 | 2.14 |
| [test_lettering.py](test_reports/20261225-132321-270628/test_lettering.log) | 9 | 18.97 |
| [test_marks.py](test_reports/20261225-132321-270628/test_marks.log) | 11 | 8.73 |
| [test_objects.py](test_reports/20261225-132321-270628/test_objects.log) | 14 | 2.7 |
| [test_ocr_review.py](test_reports/20261225-132321-270628/test_ocr_review.log) | 6 | 12.06 |
| [test_paragraphs.py](test_reports/20261225-132321-270628/test_paragraphs.log) | 17 | 21.95 |
| [test_parts.py](test_reports/20261225-132321-270628/test_parts.log) | 9 | 13.09 |
| [test_photo.py](test_reports/20261225-132321-270628/test_photo.log) | 9 | 12.44 |
| [test_pictures.py](test_reports/20261225-132321-270628/test_pictures.log) | 6 | 3.67 |
| [test_print.py](test_reports/20261225-132321-270628/test_print.log) | 9 | 11.66 |
| [test_private.py](test_reports/20261225-132321-270628/test_private.log) | 19 | 20.64 |
| [test_protect.py](test_reports/20261225-132321-270628/test_protect.log) | 12 | 17.8 |
| [test_reading.py](test_reports/20261225-132321-270628/test_reading.log) | 10 | 38.17 |
| [test_roundtrip.py](test_reports/20261225-132321-270628/test_roundtrip.log) | 5 | 4.94 |
| [test_scan.py](test_reports/20261225-132321-270628/test_scan.log) | 11 | 50.42 |
| [test_scanform.py](test_reports/20261225-132321-270628/test_scanform.log) | 8 | 24.27 |
| [test_spread.py](test_reports/20261225-132321-270628/test_spread.log) | 13 | 10.3 |
| [test_steady.py](test_reports/20261225-132321-270628/test_steady.log) | 3 | 7.06 |
| [test_table_export.py](test_reports/20261225-132321-270628/test_table_export.log) | 3 | 0.62 |
| [test_trust.py](test_reports/20261225-132321-270628/test_trust.log) | 25 | 29.23 |
| [test_upright.py](test_reports/20261225-132321-270628/test_upright.log) | 6 | 43.03 |
| [test_verify.py](test_reports/20261225-132321-270628/test_verify.log) | 17 | 34.11 |
| [test_view.py](test_reports/20261225-132321-270628/test_view.log) | 14 | 12.98 |
| [test_workflow.py](test_reports/20261225-132321-270628/test_workflow.log) | 19 | 12.94 |

The packaged self-test passed. The installed 6.29.0 executable opened and closed an isolated generated sample. Desktop and Start menu targets and icons, PDF registration and unchanged settings hash were verified.
