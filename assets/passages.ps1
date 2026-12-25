function Get-Passages([string]$Text) {
    $start = 0
    $language = ''
    foreach ($word in [regex]::Matches($Text, '\S+')) {
        $next = $language
        if ($word.Value -match '[\u0900-\u097f]') { $next = 'hi' }
        elseif ($word.Value -match '[a-z]') { $next = 'en' }
        if (($language -and $next -ne $language) -or $word.Index - $start -ge 650) {
            [pscustomobject]@{ Offset=$start; Language=$language; Text=$Text.Substring($start,$word.Index-$start) }
            $start = $word.Index
        }
        $language = $next
    }
    if ($start -lt $Text.Length) {
        [pscustomobject]@{ Offset=$start; Language=$language; Text=$Text.Substring($start) }
    }
}

