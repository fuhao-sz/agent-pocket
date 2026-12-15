param([switch]$SelfTest,[switch]$LocalOnly)
. "$PSScriptRoot\environment.ps1"
$python=Initialize-PocketPython 'runtime'
if ($SelfTest) { & $python -B app.py --self-test }
elseif ($LocalOnly) { & $python -B app.py }
else { & $python -B app.py --remote }
exit $LASTEXITCODE
