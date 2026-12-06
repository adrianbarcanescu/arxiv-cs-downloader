param(
    [string]$PdfRoot,
    [ValidateSet('Ask', 'Yes', 'No')][string]$Task = 'Ask',
    [ValidateSet('Ask', 'Yes', 'No')][string]$Start = 'Ask',
    [string]$TaskName = 'arxiv-cs-downloader',
    [switch]$Unattended
)

$ErrorActionPreference = 'Stop'
$env:PYTHONUTF8 = '1'
try {
    [Console]::OutputEncoding = New-Object System.Text.UTF8Encoding $false
} catch {
}
$MinMajor = 3
$MinMinor = 10
$WingetPythonId = 'Python.Python.3.14'

$Root = Split-Path -Parent $PSScriptRoot
if (-not (Test-Path (Join-Path $Root 'scraper-py\arxivdl'))) {
    $Root = $PSScriptRoot
}
$ScraperDir = Join-Path $Root 'scraper-py'
$ConfigPath = Join-Path $Root 'config.json'
$DataDir = Join-Path $Root 'data'
$DllPath = Join-Path $Root 'build\pdfcheck.dll'
$SetupScript = Join-Path $Root 'packaging\setup_config.py'

function Write-Step([string]$Text) {
    Write-Host ''
    Write-Host "== $Text" -ForegroundColor Cyan
}

function Stop-Install([string]$Text) {
    Write-Host ''
    Write-Host "[X] $Text" -ForegroundColor Red
    exit 1
}

function Confirm-Choice([string]$Question, [string]$Preset, [bool]$Default) {
    if ($Preset -eq 'Yes') { return $true }
    if ($Preset -eq 'No') { return $false }
    if ($Unattended) { return $false }
    $hint = if ($Default) { '[D/n]' } else { '[d/N]' }
    while ($true) {
        $answer = (Read-Host "$Question $hint").Trim().ToLower()
        if ($answer -eq '') { return $Default }
        if ($answer -in @('d', 'da', 'y', 'yes')) { return $true }
        if ($answer -in @('n', 'nu', 'no')) { return $false }
    }
}

function Test-Python([string]$Command, [string[]]$Prefix) {
    $probe = "import sys, struct; print(sys.executable); print(sys.version_info[0]); print(sys.version_info[1]); print(struct.calcsize('P') * 8)"
    try {
        $lines = & $Command @Prefix -c $probe 2>$null
    } catch {
        return $null
    }
    if ($LASTEXITCODE -ne 0 -or $null -eq $lines -or $lines.Count -lt 4) { return $null }
    $major = [int]$lines[1]
    $minor = [int]$lines[2]
    if ($major -ne $MinMajor -or $minor -lt $MinMinor) { return $null }
    if ([int]$lines[3] -ne 64) { return $null }
    $exe = $lines[0].Trim()
    $pythonw = Join-Path (Split-Path -Parent $exe) 'pythonw.exe'
    if (-not (Test-Path $pythonw)) { return $null }
    return [pscustomobject]@{ Python = $exe; Pythonw = $pythonw; Version = "$major.$minor" }
}

function Find-Python {
    $candidates = @()
    if (Get-Command py -ErrorAction SilentlyContinue) { $candidates += , @('py', @('-3')) }
    if (Get-Command python -ErrorAction SilentlyContinue) { $candidates += , @('python', @()) }
    $patterns = @(
        (Join-Path $env:LOCALAPPDATA 'Programs\Python\Python3*\python.exe'),
        (Join-Path $env:ProgramFiles 'Python3*\python.exe'),
        'C:\Python3*\python.exe'
    )
    foreach ($pattern in $patterns) {
        Get-ChildItem -Path $pattern -ErrorAction SilentlyContinue |
            Sort-Object FullName -Descending |
            ForEach-Object { $candidates += , @($_.FullName, @()) }
    }
    foreach ($candidate in $candidates) {
        $found = Test-Python $candidate[0] $candidate[1]
        if ($found) { return $found }
    }
    return $null
}

Write-Host 'arxiv-cs-downloader: instalare' -ForegroundColor Cyan
Write-Host "Folder: $Root"

Get-ChildItem -Path $Root -Recurse -File -ErrorAction SilentlyContinue |
    Unblock-File -ErrorAction SilentlyContinue

Write-Step "1/5 Python $MinMajor.$MinMinor+ (64 de biti)"
$py = Find-Python
if (-not $py) {
    Write-Host "Python $MinMajor.$MinMinor+ pe 64 de biti nu a fost gasit."
    if (-not (Get-Command winget -ErrorAction SilentlyContinue)) {
        Stop-Install 'winget lipseste. Instaleaza Python 3 de pe https://www.python.org/downloads/windows/ si ruleaza din nou install.cmd.'
    }
    if (-not (Confirm-Choice "Instalez Python ($WingetPythonId) cu winget, doar pentru utilizatorul curent?" 'Ask' $false)) {
        Stop-Install 'Fara Python aplicatia nu poate rula. Instaleaza-l si ruleaza din nou install.cmd.'
    }
    & winget install --id $WingetPythonId -e --scope user --accept-package-agreements --accept-source-agreements
    $py = Find-Python
    if (-not $py) {
        Stop-Install 'Python nu a fost gasit nici dupa instalare. Inchide fereastra si ruleaza din nou install.cmd.'
    }
}
Write-Host "[OK] Python $($py.Version): $($py.Python)"

Write-Step '2/5 Configuratie'
if (Test-Path $ConfigPath) {
    Write-Host "[OK] Pastrez config.json existent: $ConfigPath"
} else {
    $default = Join-Path $Root 'PDF'
    if (-not $PdfRoot) {
        $PdfRoot = $default
        if (-not $Unattended) {
            $answer = (Read-Host "Folderul pentru PDF-uri [Enter = $default]").Trim().Trim('"')
            if ($answer) { $PdfRoot = $answer }
        }
    }
    $PdfRoot = [System.IO.Path]::GetFullPath($PdfRoot)
    if ($PdfRoot.Length -gt 150) {
        Write-Host '[!] Cale lunga: titlurile din numele fisierelor vor fi scurtate mai mult (limita Windows de 260 de caractere).'
    }
    New-Item -ItemType Directory -Force -Path $PdfRoot | Out-Null
    New-Item -ItemType Directory -Force -Path $DataDir | Out-Null
    & $py.Python -I $SetupScript create $ConfigPath $PdfRoot (Join-Path $DataDir 'queue.sqlite')
    if ($LASTEXITCODE -ne 0) { Stop-Install 'Nu am putut scrie config.json.' }
    Write-Host "[OK] config.json creat; PDF-urile vor fi in: $PdfRoot"
}

Write-Step '3/5 Verificare'
if (-not (Test-Path $DllPath)) { Stop-Install "Lipseste $DllPath. Descarca din nou arhiva." }
$Port = & $py.Python -I $SetupScript check $ConfigPath $ScraperDir
if ($LASTEXITCODE -ne 0 -or -not $Port) {
    Stop-Install 'Verificarea a esuat (config.json sau pdfcheck.dll). Mesajul de mai sus spune cauza.'
}
Write-Host "[OK] Configuratia si verificatorul PDF (pdfcheck.dll) functioneaza; interfata: http://127.0.0.1:$Port/"

$Launcher = Join-Path $Root 'porneste.cmd'
$launcherText = "@echo off`r`nchcp 65001 >nul`r`ncd /d `"%~dp0scraper-py`"`r`nstart `"`" `"$($py.Pythonw)`" -m arxivdl serve --config `"%~dp0config.json`"`r`n"
[System.IO.File]::WriteAllText($Launcher, $launcherText, (New-Object System.Text.UTF8Encoding $false))
Write-Host "[OK] Pornire ulterioara: dublu-clic pe $Launcher"

Write-Step '4/5 Rulare automata la 22:00 (Task Scheduler)'
if (Confirm-Choice 'Activez rularea automata in fiecare noapte (22:00-06:00, cu trezirea calculatorului din sleep)?' $Task $false) {
    Push-Location $ScraperDir
    try {
        $xml = & $py.Python -m arxivdl task-xml --config $ConfigPath
    } finally {
        Pop-Location
    }
    if ($LASTEXITCODE -ne 0) { Stop-Install 'Nu am putut genera XML-ul sarcinii.' }
    & schtasks.exe /create /tn $TaskName /xml $xml /f
    if ($LASTEXITCODE -ne 0) {
        Write-Host "[!] Sarcina nu a fost creata. Ruleaza install.cmd ca administrator sau: schtasks /create /tn `"$TaskName`" /xml `"$xml`" /f"
    } else {
        Write-Host "[OK] Sarcina `"$TaskName`" ruleaza zilnic la 22:00 cat timp esti autentificat in Windows."
        Write-Host '     Trezirea din sleep cere temporizatoare de trezire permise (Optiuni de alimentare > Sleep > Allow wake timers).'
    }
} else {
    Write-Host 'Sarcina nu a fost creata. O poti activa oricand ruland din nou install.cmd.'
}

Write-Step '5/5 Pornire'
if (Confirm-Choice 'Pornesc aplicatia acum (se deschide in browser)?' $Start $true) {
    Start-Process -FilePath $py.Pythonw -WorkingDirectory $ScraperDir -ArgumentList @('-m', 'arxivdl', 'serve', '--config', "`"$ConfigPath`"")
    Write-Host "[OK] Aplicatia porneste la http://127.0.0.1:$Port/"
}

Write-Host ''
Write-Host 'Gata.' -ForegroundColor Green
Write-Host 'Ziua descarca doar in transe de o ora aprobate din interfata; noaptea (22:00-06:00) ruleaza singura.'
exit 0
