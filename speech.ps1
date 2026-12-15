param([string]$Destination)
$ErrorActionPreference='Stop'
if (!$Destination) {
    if ($env:POCKET_DATA) { $data=$env:POCKET_DATA }
    elseif (Test-Path 'D:\AgentPocket\data\devices.json') { $data='D:\AgentPocket\data' }
    else { $data=Join-Path $env:LOCALAPPDATA 'AgentPocket\data' }
    $Destination=Join-Path $data 'paraformer'
}
$name='sherpa-onnx-paraformer-zh-small-2024-03-09'
$archive=Join-Path $env:TEMP "$name.tar.bz2"
$hash='DA92B3DB5218C5BE53AAD53E57D1B6E63E7FC98A0E054FBDD6DBE18E9C6B1450'
if (!(Test-Path $archive) -or (Get-FileHash $archive).Hash -ne $hash) {
    curl.exe -fLsS --retry 3 "https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/$name.tar.bz2" -o $archive
    if ($LASTEXITCODE -or (Get-FileHash $archive).Hash -ne $hash) { throw 'Model download or verification failed' }
}
New-Item -ItemType Directory -Force -Path $Destination | Out-Null
tar.exe -xjf $archive -C $Destination --strip-components 1 "$name/README.md" "$name/tokens.txt" "$name/model.int8.onnx" "$name/test_wavs/0.wav"
if ($LASTEXITCODE) { throw 'Model unpack failed' }
Write-Host 'Chinese dictation model installed. Restart Agent Pocket.'
