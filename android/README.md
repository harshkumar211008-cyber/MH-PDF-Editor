# MH PDF Editor for Android

A native Java app for Android 8.0 and newer. There is no WebView or Internet permission. Use Open PDF or Try a sample to start. Use Save copy before closing the app. The operating system may reclaim unsaved work.

* Add text stays active between labels. Tap Font to select a standard PDF family, size, bold, italic, underline and strikethrough. Non-Latin labels are drawn as images.
* Edit text lists supported standard-font text runs. Image scans and complex encodings need a separate OCR or desktop editing step.
* More → Table creates tables with up to 20 rows and 10 columns. Reopen the saved copy and select Table to edit the grid again.
* Scan to PDF captures a page. Adjust the four corners and choose a filter. More → Scan another page appends a page. A4 is the default, with Letter available.
* Print uses Android printing or sends monochrome PCL 5e or PostScript jobs to compatible USB host printers. Choose your printer language carefully. USB OTG and hardware support are required.
* Compression targets a maximum size. Some files cannot reach the limit while preserving text and page geometry. Saving changes may invalidate signatures.
* Check for updates opens the release page in the browser. Install the signed APK to upgrade.

## Build

Use JDK 17 or later, PowerShell 7.4+, Android SDK platform 35 and build tools 35.0.0. Unpack PDFBox-Android 2.0.27.0 from Maven Central and verify the SHA-256 shown in .github/workflows/android.yml. From the project root run the following with your SDK and PDFBox paths.

```
pwsh -File android/build.ps1 -Tools /sdk/build-tools/35.0.0 -Platform /sdk/platforms/android-35/android.jar -Box /tmp/box -Dest /tmp/mh
```

Use Android apksigner with your private key for distribution. The Android workflow uses an ephemeral test key and generated samples only. The checks variant is never distributed.
