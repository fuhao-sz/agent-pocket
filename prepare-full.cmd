@echo off
chcp 65001 >nul
echo 准备个人离线包，约需 1 GB 空间。仅供自己的设备使用，请勿公开分发。
echo Creates a private offline ZIP next to the extracted folder. See THIRD_PARTY.md.
echo Tailscale Windows + Android, ntfy Android, Paraformer
choice /C YN /M "Download and verify these components"
if errorlevel 2 exit /b
"%~dp0AgentPocket.exe" --prepare-full
if errorlevel 1 echo Failed. Check disk space and network, then try again.
pause
