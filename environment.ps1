$ErrorActionPreference='Stop'
Set-Location -LiteralPath $PSScriptRoot
$work=$env:POCKET_WORK
if (!$work) {
    if (Test-Path -LiteralPath 'D:\CodexWork\Build\AgentPocket') { $work='D:\CodexWork' }
    else { $work=Join-Path $env:LOCALAPPDATA 'AgentPocket\work' }
}
$env:POCKET_WORK=[System.IO.Path]::GetFullPath($work)
$root=Join-Path $env:POCKET_WORK 'Build\AgentPocket'
$env:TEMP=$env:TMP=Join-Path $env:POCKET_WORK 'Temp\AgentPocket'
$env:PYTHONNOUSERSITE='1'
$env:PYTHONUTF8='1'
$env:PYTHONPATH=''
$env:PIP_CACHE_DIR="$root\pip"
$env:PYINSTALLER_CONFIG_DIR="$root\cache"
New-Item -ItemType Directory -Force -Path $root,$env:TEMP | Out-Null

function Initialize-PocketPython([string]$name) {
    $pythonPath="$root\$name\Scripts\python.exe"
    if (!(Test-Path -LiteralPath $pythonPath)) {
        if ($env:POCKET_PYTHON) { & $env:POCKET_PYTHON -B -m venv "$root\$name" }
        elseif (Get-Command py.exe -ErrorAction SilentlyContinue) { & py.exe -3.12 -B -m venv "$root\$name" }
        elseif (Get-Command python.exe -ErrorAction SilentlyContinue) { & python.exe -B -m venv "$root\$name" }
        else { throw 'Install Python 3.12 x64 or download the portable Windows ZIP.' }
        if ($LASTEXITCODE) { throw 'Cannot create a Python environment. Install Python 3.12 x64.' }
    }
    & $pythonPath -B -c "import sys; assert sys.version_info >= (3,12)"
    if ($LASTEXITCODE) { throw 'Python 3.12 or newer is required.' }
    $fingerprint=(Get-FileHash 'requirements.txt').Hash
    $marker="$root\$name\pocket-deps.txt"
    if (!(Test-Path $marker) -or (Get-Content $marker -Raw).Trim() -ne $fingerprint) {
        & $pythonPath -B -m pip install --disable-pip-version-check -r requirements.txt | Out-Host
        if ($LASTEXITCODE) { throw 'Dependency installation failed' }
        Set-Content -LiteralPath $marker -Value $fingerprint
    }
    return $pythonPath
}
