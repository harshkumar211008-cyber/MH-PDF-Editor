# MH PDF Editor for Android

A native Java app for Android 8.0 and newer. PDF editing works offline. The updater uses internet access to fetch release information and APKs from GitHub. It sends no PDFs or file names. Use Open PDF or Try a sample to start. Use Save copy before closing the app. The operating system may reclaim unsaved work.

## Scan shortcuts in 1.4.0

Use Scan to PDF for automatic or manual capture. Frame light paper against a darker background. Move away between automatic captures or tap the shutter. Tap Review to swipe between pages, change filters, crop, rotate, retake or split a spread. Done opens the result in the editor. Use Save copy to keep it.

Scan shortcuts includes Single side, ID card and Passport layouts for A4, a four-image collage and PDF watermarking. Check A4 preview before printing. Scans remain images without OCR.

## Convert & resize on the home screen

- Image KB / MB exports JPEG, PNG or WebP. Enter a maximum in decimal KB or MB. Large pictures may be downsampled and JPEG uses a white background. The result screen shows bytes before saving.
- PDF KB / MB recompresses eligible pictures. It preserves the PDF and text, refuses digitally signed or locked files, and warns if the result still exceeds your limit.
- Documents to PDF accepts DOCX, XLSX, PPTX, ODT, ODS, ODP, UTF-8 or UTF-16 text, Markdown, CSV, TSV and HTML. This is a text reflow onto A4 pages. It does not run macros, retrieve external pictures, calculate formulas or reproduce original styling, images, charts or slide designs. Review the preview before saving. Older binary DOC, XLS and PPT are unsupported. Images can also be combined into one PDF in picker order.
- PDF to files exports selectable text to DOCX, XLSX, TXT, Markdown, CSV or HTML. Spreadsheet columns are estimated from whitespace. Scans need a text layer for these outputs. PowerPoint uses a picture per slide. JPEG, PNG and WebP exports of multiple pages are bundled in ZIP.
- Input reads are limited to 50 MB. Picture exports support up to 100 pages, document text up to 300 generated pages and photo collections up to 30 images. Save copies to new locations.

## Editing

* Recent lists up to 12 opened PDFs and saved copies. Android must allow persistent read access. Tap × to forget a single file or Clear list to remove all links. Files remain at their original locations. Reopen older files once to list them. Reopening resumes at the last viewed page of the saved document, or the last available page if the file has become shorter. Recent does not recover unsaved changes.
* New PDF offers A4, Letter, Legal, A3 and custom sizes in inches or millimetres, portrait or landscape, 1–200 pages, three paper colours and plain, grid or ruled backgrounds.
* Tap the page counter to jump. All tools → Find text lists matching pages with optional case sensitivity. It requires a text layer.
* All tools → Pages has Move, Duplicate, Rotate and Delete. Keep at least one page. Duplication is unavailable for pages with annotations. Use Undo or Redo before saving a copy.
* Sign places a drawn signature image. It does not certify the file. Tap Comment then the page to add a PDF note. Read or delete notes in All tools → Comments on that page.
* Add text stays active between labels. Tap Font to select a standard PDF family, size, bold, italic, underline and strikethrough. Non-Latin labels are drawn as images.
* Edit text lists supported standard-font text runs. Image scans and complex encodings need a separate OCR or desktop editing step.
* All tools → Table creates tables with up to 20 rows and 10 columns. Reopen the saved copy and select Table to edit the grid again.
* Scan to PDF captures a page. Adjust the four corners and choose a filter. All tools → Scan appends a page. A4 is the default, with Letter available.
* Print uses Android printing or sends monochrome PCL 5e or PostScript jobs to compatible USB host printers. Choose your printer language carefully. USB OTG and hardware support are required.
* Compression targets a maximum size. Some files cannot reach the limit while preserving text and page geometry. Saving changes may invalidate signatures.
* Install 1.4.0 over versions older than 1.2.0 to enable updates. Automatic updates are on by default. The home screen checks at most once every six hours after a successful check. Check for updates checks immediately. Android may ask you to allow installs from this app or confirm the update. Turn Automatic updates off to stop scheduled checks.

## Build

Use JDK 17 or later, PowerShell 7.4+, Android SDK platform 35 and build tools 35.0.0. Unpack PDFBox-Android 2.0.27.0 from Maven Central and verify the SHA-256 shown in .github/workflows/android.yml. From the project root run the following with your SDK and PDFBox paths.

```
pwsh -File android/build.ps1 -Tools /sdk/build-tools/35.0.0 -Platform /sdk/platforms/android-35/android.jar -Box /tmp/box -Dest /tmp/mh
```

Use Android apksigner with your private key for distribution. The Android workflow uses an ephemeral test key and generated samples only. The checks variant is never distributed.

## Publishing updates

Include android-update.json on the latest GitHub release alongside MH-PDF-Editor-Android.apk. Provide integer versionCode and size in bytes, lowercase sha256, and tag such as v6.36.4. Increase the version code on each new Android build and keep the signing identity. The updater checks size, digest, package name, installed signer and a strictly newer version before sending the APK to Android. Retain the Windows installer and signed Windows update files on the latest release.

Tap the gear on Home to open Settings. Choose your scan paper size, manage automatic updates or check for updates now.

In 1.4.1 tap Add text and tap the page to type directly. Choose Edit text and tap a supported standard-font text line to change it. The tool stays active until switched. Drag to move a zoomed page. Use two fingers to move the page while drawing or highlighting.

## Android 1.5.0
- Tap Add text and type in two places. Tap the first label again to revise it, change its font, or clear it and tap Done to remove it. Undo restores the previous version. This works on labels created with 1.5.0 that retain their original page orientation and editing information. Use Edit text for supported older standard-font lines.
- Scan documents or import up to 30 photos. Review the crop, move pages with Earlier and Later, undo and redo changes, and tap a preview to inspect details. Automatic cropping prioritizes the main paper region.
- In Output choose Compact (100 dpi), Balanced (150 dpi) or Print (200 dpi). Enable Preserve proportions for 5 mm margins on document scans. The scan is an image PDF.
- Open All tools → Page ranges and enter 1-3, 5 to keep, delete or rotate selected pages. Use Save copy to export.

## Android 1.5.1
On Home, open Settings → Home design, select a layout and tap Done.

- Studio is the default, with large Open PDF and Scan to PDF buttons and recent files near the top.
- Midnight gives Home a dark background and lighter controls. The PDF page keeps its original colors.
- Compact puts conversions first and shows up to four recent files before Show all.

Recent files show the page you can resume on. Open a PDF and tap All tools to search for actions like extract or resize. Scan review now identifies the selected filter and separates page controls from editing actions.

Build 10 updates both Android 1.5.0 and the 1.5.1 preview. Enable Automatic updates on Home or tap Check for updates. Android may ask you to confirm installation.
