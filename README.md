# MH PDF Editor 6.36.5

Edit, sign, stamp, fill, combine, convert and protect PDFs on your own computer. No account or internet is needed.

Start it with `MH PDF Editor.exe` in `Versions\6.36.5`. Keep that folder together: the program needs the files beside it.

## The window

- **Top bar:** your open files, a box to find words in the PDF, undo, redo, print, open, dark mode, **Convert** and **Save**.
- **Ribbon:** tabs **Home, Edit, Comment, Pages, Convert, Protect** and **Forms**, each with its tools in named groups. **Home** has the everyday ones. The arrow at the right, a double-click on a tab, or Ctrl+F1 folds the ribbon away, and it stays folded next time; **Find a tool** (Ctrl+K) finds any tool by name.
- **File:** the red **File** tab opens a page with New, Open, Save, Print, recent files, dark mode and help. Right-click a recent file to show it in its folder or remove it from the list; **Clear list** removes them all. Esc or **Back** returns to your page.
- **Left panel:** **Pages** shows the pages, with **+** to insert or extract pages; **Bookmarks** lists the file's bookmarks, click one to go there; **Files** lists files attached to the PDF, with their number on the tab.
- **Bottom bar:** page number, messages, and zoom: drag the slider, pick a size, or fit the page or the width.

## Common tasks

| To do this | Do this |
|---|---|
| Find help | Press **F1** for the editor guide or **Ctrl+K** to find a tool by name. |
| Change words | Double-click them, or choose **Edit text** and click them, then type on the page. Font, size and color stay the same. Lines flow again. With **Edit text**, drag a paragraph to move it |
| Change one line only | **Edit text**, then turn off **Whole paragraphs** |
| Search several local PDFs offline | Press **Ctrl+Shift+F** from the start screen or editor, click **Choose PDFs**, select files with Ctrl or Shift, and enter a phrase. Double-click a result or press Enter to jump to the page. **Stop** keeps partial results. **Details** lists skipped files or incomplete pages. Open protected files with their password first. Open tabs use current edits. No persistent search index is created. |
| Search comments, bookmarks and form values | **Ctrl+Shift+F** or **Ctrl+F > Advanced**. Select the sources, type a phrase and double-click a result. Results cover the first 2,000 matching items across the selected PDFs or current document, one per text block, comment, local bookmark or text/list field. Password fields are skipped. Run OCR first on image-only pages. |
| Read scans with colored edges | **Convert > Read scans** ignores narrow solid stripes at the top or bottom of the recognition image. The visible page stays intact. Check names and word spacing. |
| Keep a signed or externally changed original | Press **Ctrl+Shift+S** and choose a separate file. Choosing the current path still checks for outside edits and signature risks. Decline to keep your draft open. |
| Scan repeated pages | Identical scan images at the same resolution are read once per batch. The cache is discarded when the batch finishes. |
| Format a selection | In Edit text or an added text box, select letters and press Ctrl+B, Ctrl+I or Ctrl+U. Delete removes selected text. Scans and original complex-script paragraphs do not support these range styles. |
| Cancel compression | Cancel while the editor checks quality levels. You can retry with a different size limit. |
| Mobile app | Home → Mobile app shows the direct Android 1.4.0 APK QR code. Choose iPhone for the Safari web app. Copy link follows the selected platform. |
| Find and replace | Ctrl+H → **Replace all**. Review each occurrence, uncheck matches to keep and choose **Replace selected**. Ctrl+Z reverses the group. |
| Read text in photos on a page with existing text | Choose **Convert > Read scans**, then click a recognized line to edit it. You can also double-click a photo in Hand mode and accept the prompt. |
| Edit a scanned paragraph | Click the first recognized line with **Edit text**, choose **Edit more lines**, then set the number of aligned lines before typing. Keep one line per row or select **Wrap paragraph** to flow text within the selected rows. Centered blocks use the original width of each row. For mixed scripts the editor looks for matching letters on the line to estimate font weight and color. Check the lines and click **Apply**. Undo restores the group. |
| Edit a scanned table heading | Choose **Edit text** and click inside the heading. Smaller word boxes take priority over large overlapping OCR boxes, including on rotated pages. On tinted scans the editor samples paper above and below the old words and adjusts stroke weight for the new line. The editor keeps words separate when you edit again. Leave clear space for longer text. If a rule or nearby text blocks the change, shorten the line. Zoom in to check the match before saving. |
| Leave an edit without applying it | Choose **Cancel edit** beside **Done**. Earlier edits stay in the document, even if the latest edit was blocked. |
| Change words in a scan or picture | **Edit text**, click the page and let the app read it, then click a line. The new words get the font, size, bold and color of the old ones, in English and Hindi. Reading a full page can take 10 to 20 seconds, and you can cancel it. Words on colored bands are read too |
| A scan lying on its side or upside down | Read it as usual (**Edit text** and click it, or **Convert > Read scans**). The page is turned upright for you; Ctrl+Z turns it back. Pages with only a few words, like ID cards, are left as they are: turn them with **Rotate** |
| Replace, move, save or delete a picture | **Edit text**, click the picture |
| Change the words in a picture on a page | **Edit text**, click the picture, choose **Read the words in it**, then click a line |
| Add text | **Add text**, click the page, type |
| Sign | **Sign**, draw, type or load a photo, then click the page. Only the signature is taken from a photo |
| Stamp | **Stamp**, choose one or make your company stamp, then click the page |
| Repeat a stamp or initials | Select it, choose **More pages**. Right-click a repeated item to delete it from all pages |
| Limit printing or copying | **Protect > Protect PDF > Limit what readers can do** |
| Lock, unlock or convert many files | **Many files at once** on the home screen |
| Fill a form | Click a field and type. Tab moves to the next one |
| Copy text | Drag across it, then Ctrl+C |
| Read a book with a separate cover | **Home > Book view** puts the cover alone on the right, then shows pages 2–3, 4–5 and so on. Click **Book view** again for one page at a time. The app remembers the layout. |
| Read two pages side by side | **Home > Two pages**. **Fit page** then shows a whole pair. Click it again for one page at a time; the choice is remembered |
| Follow the page while listening | Open **Pages** on the left. **Home > Read aloud** keeps the current thumbnail selected and scrolls it into view. |
| Start reading at a word | Drag across the words, then choose **Home > Read aloud**. The yellow highlight starts at the first selected word and continues beyond the selection. |
| Listen in Hindi | Add a Hindi voice under **Windows Settings > Time & language > Speech > Manage voices**, then choose **Home > Read aloud**. The reader detects Devanagari and switches between installed Hindi and English voices. If the Hindi voice is unavailable, the app warns you that Hindi words may be skipped. |
| Listen to a PDF | **Home > Read aloud**. With no selection, reading starts at the top of the current page and goes on to the end; the word being spoken is marked in yellow. Pause, change the speed or stop in the bar under the ribbon; **Go on** starts again with the word it paused on. It uses offline Windows voices. Scans need **Convert > Read scans** first |
| Check uncertain scan words | In **Convert > Read scans**, tick **Review uncertain words**. The extra reading takes longer. Select a row to compare the first reading and possible alternative against the scan. **Go to word** takes you to that spot. Use **Edit text** to correct it. Only the first reading goes into the PDF. Both readings may miss errors. |
| Save part of a page as a PNG | Choose **Edit > Snapshot**, hold **Shift** and drag around the area, then choose a filename. The clipboard and PDF stay unchanged. |
| Copy part of a page as a picture | **Edit > Snapshot**, drag around it, then paste with Ctrl+V into Word, an e-mail or a chat. The picture is sharp (200 dpi) and the PDF does not change |
| Open a file attached to a PDF | **Files** in the left panel, then double-click it. An attached PDF opens in a new tab; other files open in their own program. Programs and scripts are never opened from a PDF: use **Save** (the arrow) to keep a copy if you trust it |
| Attach a file to a PDF | **Files** in the left panel, then **+**, or drop files on that list, or **Convert > Attach file**. Save to keep it. Remove it with the bin; Ctrl+Z brings it back |
| Lock or unlock | **Protect > Protect PDF** or **Remove password** (you need the password) |
| Turn a file into a PDF | Open it or drop it on the window: Word, Excel, PowerPoint, web page, text, CSV, Markdown, e-book, SVG or picture |
| Turn a PDF into another file | **Convert**, then choose Word, Excel, PowerPoint, pictures, web page, text or Markdown |
| Sign with a certificate | **Protect > Certificate**. Use a .pfx file, a Windows certificate or a USB token, or make your own |
| Check multiple PDFs | On a signed PDF, choose **Details > Check multiple PDFs**. Select saved PDFs and review the summary and certificate details. Use **Save report** for a combined text report. Open password-protected files separately. |
| File changed on disk | While a signed PDF is open, the editor checks for changes to its size or modification time. **Verify signatures** also compares the saved bytes against the opened version. A mismatch clears the previous verdict. Save any edits under a different name and reopen the saved PDF to check it. |
| Verify a signature | Open the signed PDF. The banner shows the most serious result, including expired and not-yet-valid certificates. A signer-reported time alone cannot clear an expiry warning. Click **Details** to retry an incomplete check. Choose **Save report** to export the offline verdicts, PDF hash and certificate fingerprints to a new text file. Unsaved changes are excluded. Revocation is not checked. |
| Trust a signer you know | **Details > Trust this signer**. Compare the fingerprint with the signer first |
| See what changed between two files | **Pages > Compare** checks text, colors, layout and links. It uses thumbnails to match scans and distinguish pages with identical text but different graphics. Purple outlines mark changed links. Blue outlines mark added, removed or edited sticky notes. Review **Link changes** and **Sticky note changes** before sharing because the report includes addresses and old and new note text. Small visual differences or nearly identical scans can still require manual review. |
| Use a photo of a stamp | **Stamp > Use a photo of a stamp**. Only the stamp is taken. Drag a box if the wrong part was found |
| Replace the open PDF | Drop a file on the red Replace area. The green Merge area lets you choose which pages to keep in a new tab |
| Add a header or footer | **Pages > Header and footer**. Put text, page numbers, the date or the file name left, center or right. Choose it again to change or remove them |
| Save a copy for long-term storage | **Convert > Archive copy** makes a PDF/A-2b file. Your open PDF does not change |
| Turn phone photos into clean pages | **Scan photos** on the home screen or under **Pages**. The app finds the paper, straightens it and removes shadows. Drag the green dots if needed |
| Put both sides of an ID card on one page | **Scan photos**, add both photos, then choose **ID card, front and back**. Each side has its real size |
| Get a file under 200 KB | **Convert > Compress > Under a size limit**. The app keeps the best quality that fits |
| Check for attachments before sharing | **Protect > Private details** shows how many attached files were found. Their contents are not searched. Review them in **Files** or tick **Remove all attached files** to remove them together. **Ctrl+Z** restores the files and any details hidden in the same step. |
| Hide phone, Aadhaar, PAN or other private details | **Protect > Private details**. Type names to hide them too, untick what should stay, then choose **Hide permanently** |
| Add a watermark or logo | **Pages > Watermark**. Choose it again to change or remove it |
| Add a QR code (website, UPI, Wi-Fi…) or barcode | **Edit > QR code**, then click on the page |
| Read the QR codes on a page | **Edit > QR code > Read codes on this page** |
| Fill one form for many people | **Forms > Fill from a list** with an Excel or CSV file |
| Make all pages A4 or another size | **Pages > Page size** |
| Split by chapters or file size | **Pages > Split**, then choose **Bookmarks** or **File size** |
| Make bookmarks automatically | **Pages > Bookmarks > Find headings** |
| Turn a crooked scan upright | **Pages > Straighten** |
| Make a printed or scanned form fillable | **Forms > Find fields**, then click a field and type. Remove an unwanted one with **Edit field > Delete field** |
| Tick boxes on a printed form | **Edit > Tick**, then click each box. Choose a tick, cross or dot in the bar. Click a tick to remove it |
| Add a link | Select words and choose **Link**, or use **Edit > Link** and drag over a picture. Right-click a link to change or remove it |
| Zoom | Ctrl+wheel, or click the percentage at the bottom. Files open at 100% (Ctrl+1). Ctrl+0 fits the page |
| Print | Ctrl+P: preview, pages, copies, both sides, booklet, pages per sheet, scale, color and quality |
| Find any tool | Ctrl+K |

Text, pictures, signatures, stamps and shapes stay movable after saving. **Edit > Fix marks** makes them permanent.

## Where things are kept

Everything the app stores is in the `Data` folder of `D:\MH PDF Editor`:

- `Backups`: the earlier version of each file you save over (the latest 40)
- `Recovery`: unsaved work, written every 15 seconds and removed when you save or close
- `Signatures` and `Stamps`: the ones you chose to keep, and your stamp logo
- `Certificates`: signing certificates you made here. Each is protected by its password. Back them up, because a lost one can't be recreated
- `settings.ini`: recent files, theme and your stamp text

## Good to know

- Edited text keeps its original font when the PDF or Windows has the letters. Otherwise the app uses the closest font and tells you.
- An archive copy (PDF/A) has no password, attachments, form fields or digital signature. A page with something PDF/A can't hold exactly is stored as a picture at 300 dpi, and the app names it. The app doesn't include a PDF/A checker. If an office requires proof, check the file with the free veraPDF.
- **Find fields** works on forms made on a computer and on clear scans (200 dpi or more). On poor scans it misses more places. It can always miss a place or find one too many, so look over the form before you send it.
- **Private details** can miss unusual spellings and anything inside pictures, signatures or stamps. On scans, use **Recognize text** first. Always look through the pages before you share them.
- **QR code** for payments: check the UPI ID and scan the code once with your own phone before you share it.
- **Fill from a list** fills text, checkboxes and drop-downs. Round choice buttons and signatures stay as they are.
- **Find headings** looks for lines that are larger or bolder than the rest, so check the list it makes.
- **Straighten** is for scans that lean by up to 8 degrees. Use it before adding text, stamps or links to the page.
- Photos added to a PDF lose their hidden details, such as the place where they were taken.
- **Scan photos** reads JPG, PNG, WebP and iPhone HEIC photos. HEIC needs two Windows extensions, HEIF Image and HEVC Video, which are installed on this computer. Curled or folded paper is not flattened. **Clean color** fades large colored areas, so use **Original color** for cards and pictures.
- Compressing to a very small size makes pictures and scans less sharp. The app tells you, so check that they can still be read.
- Text and lines stay sharp at every zoom level. Pictures and scans are only as sharp as the file allows.
- A header or footer is placed over the page, so choose a distance from the edge where nothing is printed yet.
- Hindi and other Indian scripts can be searched, copied and changed like English, also in PDFs made by Word or Edge. A changed Hindi line is drawn in the app's own Hindi font, so it can look a little different from the lines around it.
- Some files, including ones edited with version 4.8 or older, store joined Hindi letters wrongly. The app then leaves those words alone and says so. Use **White out** and **Add text** for them.
- If changed text needs more lines than there is room for, the app says so and changes nothing.
- In a scan, old words are covered, not removed, and the new ones use the closest matching font. A shorter word leaves a small gap. Check the recognized words before saving.
- Turned pictures, and pictures inside a group, can't be replaced.
- **White out** only covers content. Use **Protect > Redact** to remove it. A backup of the unredacted file can remain in `Data\Backups`.
- **Sign** and **Stamp** add pictures. **Protect > Certificate** adds a digital signature. Editing the file afterwards breaks that signature.
- A certificate you make yourself shows that a file is unchanged, but nobody has confirmed your name. For legal signing, use a certificate from a licensed authority.
- Signatures are checked without internet, so a certificate cancelled by its issuer isn't noticed. The signing time comes from the signer's computer.
- Word, Excel and PowerPoint files are converted by the Microsoft Office on this computer. Macros stay off. Web pages use Microsoft Edge with scripts and internet access off.
- PDF to Word keeps text styles, tables and pictures, but complex layouts can shift. PowerPoint export makes one picture per page.
- From a photo, a signature and a stamp in different colors can be separated even where they cross. In the same color they can't, so both are kept. Short pieces of notebook lines can stay beside a mark.
- **Both sides** is offered only when the printer can turn the paper over. Otherwise print odd pages, then even pages.
- Print and copy limits depend on the reader program obeying them. Use a password to open for real protection.
- Locked files use AES-256. Current readers support it, but some small Windows apps don't.
- Exported Word, Excel, picture and text files have no password.

## For developers

Python 3.11 is in `..\.venv`. `run_checks.py` runs every test. If veraPDF is in `..\analysis\tools\verapdf`, the archive copies are checked with it too. `build.ps1` tests, builds, self-tests the result and places it in `..\Versions`.

The PDF engine is PyMuPDF / MuPDF (AGPL-3.0). The interface uses PySide6 / Qt. Icons are from Lucide. The logo lettering is drawn from Red Hat Text (SIL Open Font License). Licence texts are in `assets`.

## Local regression checks

From the source directory run `& .\qa.ps1` in PowerShell. This uses the existing project environment with psutil, Pyflakes and PDFium under the project QA tools, plus the existing Office, Java and veraPDF prerequisites. Reports are under `test_reports`. Run the app with `& '..\.venv\Scripts\python.exe' main.py`.

## [MH PDF Editor for phones](https://harshkumar211008-cyber.github.io/MH-PDF-Editor/)

Open the link in Chrome on Android or Safari on iPhone and add it to your home screen. Open once while connected and wait for **Offline ready**. Files stay on the device. Save a copy before closing. Edits add text labels and ink on top of existing content. A drawn signature is a visual mark. It does not certify a PDF.

Use **Merge PDFs** to select two or more unlocked files and check the pages you want. Digital signatures and interactive forms may not survive combining or editing. **Resize & compress** uses decimal KB and MB. It can make JPEG, WebP, PNG or PDF copies of images and image-only PDFs of up to 60 pages. Other files become ZIP archives. Check output quality and size before using a copy. Files over 50 MB are excluded from mobile compression.

The mobile client in docs includes PDF.js 4.10.38, pdf-lib 1.17.1 and Lucide icons. Licenses are in docs/vendor. To run offline checks, install playwright-core 1.56.1, set PLAYWRIGHT_MODULE to playwright-core and CHROME_PATH to your Chrome executable, then run `node mobile-check.cjs`.

## Automated checks

Pushes and pull requests trigger both mobile checks and the full Windows test runner. Windows checks report skipped groups and upload test logs. Four round trips require licensed desktop Word, Excel and PowerPoint. Run `./qa.ps1` on the configured Windows workstation to include them.
