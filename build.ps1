param([switch]$WithSpeechModel,[string]$OutputDirectory)
. "$PSScriptRoot\environment.ps1"
$python=Initialize-PocketPython 'packenv'
$version=& $python -B -c "import paths;print(paths.VERSION.rsplit('.',1)[0])"
if ($LASTEXITCODE) { throw 'Unable to determine release version' }
if (!$OutputDirectory) { $OutputDirectory=Join-Path $env:POCKET_WORK "Releases\AgentPocket\$version" }
New-Item -ItemType Directory -Force -Path $OutputDirectory | Out-Null
& $python -B -m pip install --disable-pip-version-check pyinstaller==6.22.3
if ($LASTEXITCODE) { throw 'Packager installation failed' }
# Conda provides SQLite, OpenSSL and their runtime dependencies here.
$native=& $python -B -c "from pathlib import Path;import sys;print(Path(sys.base_prefix)/'Library'/'bin')"

$extra=@()
if ($WithSpeechModel) {
    $model="$root\paraformer"
    & "$PSScriptRoot\speech.ps1" -Destination $model
    $extra=@('--add-data',"$model\tokens.txt;paraformer",'--add-data',"$model\model.int8.onnx;paraformer",'--add-data',"$model\README.md;paraformer")
}
$originalPath=$env:PATH
try {
    if (Test-Path -LiteralPath $native) { $env:PATH="$native;$originalPath" }
    & $python -B -m PyInstaller @extra --collect-binaries sherpa_onnx --clean --noconfirm --onedir --console --name AgentPocket --add-data "$PSScriptRoot\web;web" --hidden-import uvicorn.logging --hidden-import uvicorn.loops.asyncio --hidden-import uvicorn.protocols.http.h11_impl --hidden-import uvicorn.lifespan.on --hidden-import PIL.PngImagePlugin --distpath "$root\dist" --workpath "$root\build" --specpath "$root" app.py
    if ($LASTEXITCODE) { throw 'Build failed' }
} finally {
    $env:PATH=$originalPath
}
$folder="$root\dist\AgentPocket"
foreach ($file in 'README.md','README.zh-CN.md','PRIVACY.md','CHANGELOG.md','LICENSE','THIRD_PARTY.md','install.ps1','install.cmd','speech.ps1') {
    Copy-Item -LiteralPath $file -Destination $folder -Force
}
foreach ($file in 'CONTRIBUTING.md','SECURITY.md') {
    Copy-Item -LiteralPath $file -Destination $folder -Force
}
New-Item -ItemType Directory -Path "$folder\docs" -Force | Out-Null
foreach ($file in 'preview.png','mobile.md','mobile.zh-CN.md','assistant-zh.png','assistant-en.png','connect-zh.png','connect-en.png','pair-zh.png','pair-en.png','alerts-zh.png','alerts-en.png') {
    Copy-Item -LiteralPath "docs\$file" -Destination "$folder\docs" -Force
}
& $python -B tools/notices.py "$folder\_internal\licenses"
if ($LASTEXITCODE) { throw 'License collection failed' }
Copy-Item -LiteralPath 'prepare-full.cmd' -Destination $folder -Force
& $python -B tools/inventory.py $folder
if ($LASTEXITCODE) { throw 'Distribution inventory failed' }
try {
    $env:PATH = "$env:SystemRoot\System32;$env:SystemRoot"
    & "$folder\AgentPocket.exe" --self-test
    if ($LASTEXITCODE) { throw 'Smoke test failed' }
} finally {
    $env:PATH=$originalPath
}
$zip=Join-Path $OutputDirectory 'AgentPocket-Windows-x64.zip'
if ($WithSpeechModel) { $zip=Join-Path $OutputDirectory 'AgentPocket-Windows-x64-PrivateSpeech.zip' }
Compress-Archive -Path $folder -DestinationPath $zip -Force
$hash=(Get-FileHash $zip -Algorithm SHA256).Hash
Set-Content -Encoding Ascii -Path "$zip.sha256" -Value "$hash  AgentPocket-Windows-x64.zip"
Write-Host "Package verified: $zip"
