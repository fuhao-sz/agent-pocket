param([string]$Destination,[switch]$NoShortcut,[switch]$NoLaunch,[switch]$ChooseDirectory)
$ErrorActionPreference='Stop'
if (!$Destination) { $Destination=Join-Path $env:LOCALAPPDATA 'Programs\AgentPocket' }
if ($ChooseDirectory) {
    Add-Type -AssemblyName System.Windows.Forms
    $dialog=New-Object System.Windows.Forms.FolderBrowserDialog
    $dialog.Description='选择安装位置，将在此目录下创建 AgentPocket 文件夹。 Choose where to install Agent Pocket.'
    $dialog.SelectedPath=Split-Path $Destination -Parent
    if ($dialog.ShowDialog() -ne 'OK') { return }
    $Destination=$dialog.SelectedPath
    if ((Split-Path $Destination -Leaf) -ne 'AgentPocket') { $Destination=Join-Path $Destination 'AgentPocket' }
}
$Destination=[System.IO.Path]::GetFullPath($Destination)
if (($Destination.TrimEnd('\')+'\').StartsWith($PSScriptRoot.TrimEnd('\')+'\',[StringComparison]::OrdinalIgnoreCase)) { throw 'Choose a different installation folder.' }
if (Test-Path $Destination) {
    if ((Get-ChildItem -LiteralPath $Destination -Force) -and !(Test-Path (Join-Path $Destination 'AgentPocket.exe'))) {
        throw 'Choose an empty folder or an existing Agent Pocket installation.'
    }
}
New-Item -ItemType Directory -Force -Path $Destination | Out-Null
foreach ($file in 'AgentPocket.exe','_internal','README.md','README.zh-CN.md','PRIVACY.md','CHANGELOG.md','THIRD_PARTY.md','LICENSE','speech.ps1','docs','CONTRIBUTING.md','SECURITY.md') {
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot $file) -Destination $Destination -Recurse -Force
}
if (Test-Path -LiteralPath "$PSScriptRoot\offline") {
    Copy-Item -LiteralPath "$PSScriptRoot\offline" -Destination $Destination -Recurse -Force
}
$exe=Join-Path $Destination 'AgentPocket.exe'
& $exe --self-test
if ($LASTEXITCODE) { throw 'Installation check failed' }
if (!$NoShortcut) {
    $desktop=[Environment]::GetFolderPath('Desktop')
    $shortcut=(New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path $desktop 'Agent Pocket.lnk'))
    $shortcut.TargetPath=$exe
    $shortcut.WorkingDirectory=$Destination
    $shortcut.Save()
}
if (!$NoLaunch) { Start-Process -FilePath $exe -WorkingDirectory $Destination -WindowStyle Hidden }
