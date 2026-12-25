# Convert one file with Microsoft Office. The job file holds the paths, so no path is run as code.
param([Parameter(Mandatory)][string]$Job)
$ErrorActionPreference = 'Stop'
$task = Get-Content -LiteralPath $Job -Raw -Encoding UTF8 | ConvertFrom-Json
$app = $null; $file = $null; $keep = $false
try {
    switch ($task.kind) {
        'word-pdf' {
            $app = New-Object -ComObject Word.Application
            $app.Visible = $false
            $app.DisplayAlerts = 0
            $app.AutomationSecurity = 3
            # A wrong password makes a protected file fail instead of waiting for an answer.
            $file = $app.Documents.Open($task.source, $false, $true, $false, 'no-password')
            $file.ExportAsFixedFormat($task.target, 17)
        }
        'excel-pdf' {
            $app = New-Object -ComObject Excel.Application
            $app.Visible = $false
            $app.DisplayAlerts = $false
            $app.AutomationSecurity = 3
            $app.EnableEvents = $false
            $file = $app.Workbooks.Open($task.source, 0, $true, 5, 'no-password')
            foreach ($sheet in $file.Worksheets) {
                try {
                    if ($sheet.PageSetup.Zoom -ne $false) {
                        $sheet.PageSetup.Zoom = $false
                        $sheet.PageSetup.FitToPagesWide = 1
                        $sheet.PageSetup.FitToPagesTall = $false
                    }
                } catch { }
            }
            $file.ExportAsFixedFormat(0, $task.target)
        }
        { $_ -in 'powerpoint-pdf', 'pictures-powerpoint' } {
            # PowerPoint shares one program with any presentation that is already open.
            $app = New-Object -ComObject PowerPoint.Application
            $keep = $app.Presentations.Count -gt 0
            if ($task.kind -eq 'powerpoint-pdf') {
                $app.AutomationSecurity = 3
                $file = $app.Presentations.Open($task.source, -1, 0, 0)
                $file.SaveAs($task.target, 32)
            } else {
                $file = $app.Presentations.Add(0)
                $file.PageSetup.SlideWidth = $task.width
                $file.PageSetup.SlideHeight = $task.height
                $n = 0
                foreach ($p in $task.pictures) {
                    $n++
                    # 12 is the blank slide layout.
                    $slide = $file.Slides.Add($n, 12)
                    [void]$slide.Shapes.AddPicture($p.path, 0, -1, $p.left, $p.top, $p.width, $p.height)
                }
                $file.SaveAs($task.target, 24)
            }
        }
        default { throw 'Unknown conversion' }
    }
} catch {
    [Console]::Error.WriteLine($_.Exception.Message)
    exit 1
} finally {
    try {
        if ($file) { if ($task.kind -like '*powerpoint*') { $file.Close() } else { $file.Close($false) } }
    } catch { }
    try { if ($app -and -not $keep) { $app.Quit() } } catch { }
    if ($file) { [void][Runtime.InteropServices.Marshal]::ReleaseComObject($file) }
    if ($app) { [void][Runtime.InteropServices.Marshal]::ReleaseComObject($app) }
}
