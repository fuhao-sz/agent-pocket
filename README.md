# Agent Pocket

[**Windows x64 ZIP**](https://github.com/fuhao-sz/agent-pocket/releases/latest/download/AgentPocket-Windows-x64.zip) · [Phone setup with screenshots](docs/mobile.md) · [中文安装图解](docs/mobile.zh-CN.md) · [简体中文](README.zh-CN.md)

Start a coding task on your Windows PC from your phone. Follow Codex and Claude Code as they work, send a follow-up with a screenshot, and open the result on Android or iPhone. The agents run on your own computers. The mobile client is an installable web app.

## Downloads

| Device | What to install for remote access |
| --- | --- |
| Windows 10/11 x64 | [Agent Pocket ZIP](https://github.com/fuhao-sz/agent-pocket/releases/latest/download/AgentPocket-Windows-x64.zip) and [Tailscale for Windows](https://tailscale.com/download/windows) |
| Android | [Tailscale](https://tailscale.com/download/android) or [official APK](https://pkgs.tailscale.com/stable/#android) |
| iPhone | [Tailscale on the App Store](https://apps.apple.com/us/app/tailscale/id1470499037?ls=1) · [iOS download page](https://tailscale.com/download/ios) |
| Android alerts only | [ntfy APK](https://github.com/binwiederhier/ntfy-android/releases/latest) · [Other official options](https://ntfy.sh/#subscribe) |

**On your phone**, connect Tailscale, scan the QR code in **Devices** on your PC and add Agent Pocket to your home screen. No separate Agent Pocket APK is needed. Try built-in notifications before installing ntfy. [Follow the illustrated steps](docs/mobile.md).

[Releases and checksums](https://github.com/fuhao-sz/agent-pocket/releases) · [Privacy](PRIVACY.md) · [Third-party software](THIRD_PARTY.md)

![Project chats, a live Codex reply and the multi-PC overview, shown with sample data](docs/preview.png)

[![Windows build](https://github.com/fuhao-sz/agent-pocket/actions/workflows/windows.yml/badge.svg)](https://github.com/fuhao-sz/agent-pocket/actions/workflows/windows.yml) · [Apache 2.0](LICENSE) · [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md)

**Only pair trusted devices.** They can read conversations across projects and start tasks using your PC's accounts. Keep the service on a private network.

## Setup assistant in 2.6

Download the standard **AgentPocket-Windows-x64.zip (Lite)**, extract everything and run `install.cmd` to choose a parent folder. You can also run `AgentPocket.exe` directly.

1. Open **Devices → Setup assistant**. Install and sign in to either agent. WinGet can install or upgrade supported CLIs with Windows prompts. Restart Agent Pocket if a newly installed CLI is missing.
2. **Install recommended** adds missing Tailscale and Paraformer components. For remote access alone, install just Tailscale. Sign in to Tailscale yourself. Failed downloads can be retried.
3. Expand **Phone setup** for official QR codes. To transfer an APK via the PC, choose **Get APK on PC**, pair over LAN only on trusted Wi-Fi after verifying the certificate fingerprint and open **Devices → Computers** on the phone. After joining Tailscale, enable remote access and pair again at the new address.
4. Use **Check updates** on demand. Review each update before installing. Tailscale upgrades can interrupt connections. For Agent Pocket, download the new ZIP, finish active tasks, stop the service and reinstall to the same location. Confirm mobile updates on your phone. Custom speech paths are managed separately.

**Private Full ZIP** · Run `prepare-full.cmd` in a fresh Lite extraction on a connected PC and press Y. Allow about 1 GB of free space. Copy the resulting Full ZIP to another PC you own. Keep the offline folder when extracting. Recommended components can be installed offline. Sign-in, networking and update checks still require internet. Keep the archive private. [Third-party terms](THIRD_PARTY.md)

## Manual setup

1. On Windows 10 or 11 x64, install and sign in to [Codex](https://developers.openai.com/codex/cli/) or [Claude Code](https://code.claude.com/docs/en/setup). Install [Tailscale](https://tailscale.com/download) on the PC and phone. Join the same private network.
2. Download [AgentPocket-Windows-x64.zip](https://github.com/fuhao-sz/agent-pocket/releases/latest) and extract the whole archive. Double-click `install.cmd` for a per-user installation with a desktop shortcut, or run `AgentPocket.exe` directly. The bundle includes Python. Keep the service running. Use **Devices → Stop service** before upgrading.
3. Open **Devices** on the computer. Check the detected software and enable remote access. Scan the QR code on the phone. For an app icon, use **Add to Home Screen** in Safari or **Install app** in Chrome. Open the icon before pairing.
4. Enter the single-use eight-digit code within five minutes. Only pair trusted devices. A paired phone can read session history and trigger work using the computer account and quota. Switch language with **EN** or **中文** before drafting a message.
5. For another computer, repeat setup on that PC. From the phone, choose **Devices → Computers**, pick the other PC and enter its code. Both computers must remain reachable. **Overview** refreshes every 15 seconds. Select a task to jump to its chat.

## Work from your phone

- Create a chat in a registered project. Add other folders in the desktop console. Choose a skill, plugin, model, effort and mode. Codex offers Normal, Plan and Goal. Available models depend on the CLI. Claude uses Sonnet, Opus and Haiku aliases subject to account support.
- Tap **+** for photos, camera and files. Six files per message, 25 MB each. Selecting a file uploads it immediately. Tap the microphone for an editable draft. Local Chinese dictation is optional. See [model setup](THIRD_PARTY.md).
- Tasks run directly by this service stream visible reply text. Pause interrupts the current turn. Resume continues the conversation in another turn and can incur costs. Goal resumes through the native goal API. Stop retains a paused goal. Claude pause ends the managed CLI and depends on saved history to resume. Pauses expire after six hours. Existing edits and external jobs may remain after stopping.
- Desktop-owned tasks sync saved events every three seconds and remain controlled by their owner. Queued messages are receipts of submission only. Custom settings wait up to six hours for the original writer to release the chat. Cancel the wait or explicitly run in a separate branch. Branches share the project directory. Avoid concurrent edits to the same file.
- Markdown replies include tables, code highlighting, copy and HTTP links. Local artifacts can be opened or downloaded. The reader displays the latest 90 visible events, limited to 12,000 characters each.
- Usage covers visible sessions. Codex supplies indexed token totals and turn durations. Claude includes cache tokens and uses a bounded history for large files. Branches can share history. Totals are estimates, unsuitable for billing. **Check Codex quota** requests provider-reported windows where supported.
- Web Push is optional. iOS requires a home-screen installation on 16.4 or newer. Android can use ntfy private alerts instead. Set up each PC separately for background alerts. The primary PC proxies paired hosts and processes local voice input.

## Source and development

Use Windows x64 with Python 3.12. Run `start.cmd` to prepare an isolated environment and start the console. For desktop-only use, run `powershell -NoProfile -ExecutionPolicy Bypass -File .\start.ps1 -LocalOnly`. The desktop console binds to loopback port 8765. Tailscale Serve forwards private HTTPS on port 8443 to loopback 8766. LAN-only mode uses port 8767 with a self-signed certificate. Verify its fingerprint on a trusted network. See [privacy](PRIVACY.md).

| Variable | Purpose |
| --- | --- |
| POCKET_DATA | Private data directory, normally %LOCALAPPDATA%\AgentPocket\data |
| POCKET_WORK | Environment, build, cache and release root, normally %LOCALAPPDATA%\AgentPocket\work |
| POCKET_PYTHON | Python executable for source setup |
| POCKET_TAILSCALE | Optional path to tailscale.exe |
| POCKET_SPEECH | Optional directory containing model.int8.onnx and tokens.txt |
| POCKET_INSTALLER | Optional ZIP to share with paired devices |

Existing data and build directories from earlier versions are detected. Keep private folders outside the checkout. The bundled installer accepts `-Destination`, `-NoShortcut` and `-NoLaunch`.

### Checks and packaging

Run the following in a dedicated Python environment. The browser fixture needs Node.js 22+, playwright-core and Microsoft Edge. The isolated Codex test uses a local canned model and temporary home. It requires a compatible Codex CLI. It does not send a paid model request.

```powershell
python -m pip install -r requirements.txt
python -B -m unittest discover -s tests -v
npm install --no-save --no-package-lock --ignore-scripts playwright-core
python -B tests/two_hosts.py
python -B tests/codex_local.py
powershell -NoProfile -ExecutionPolicy Bypass -File .\build.ps1
```

The build produces a portable ZIP and SHA-256 checksum in the versioned Releases directory. The Windows workflow tests, packages and smoke-tests a temporary installation. It uploads a build artifact without publishing a release. The standard build excludes speech model weights. For a private build with local speech, review the model terms first and pass `-WithSpeechModel`.

Compatibility depends on local Codex and Claude Code storage formats. Tested with Codex CLI 0.177.4. Optional fields may be unavailable on other versions. Desktop features use Windows process flags and DPAPI. This is an independent project.

## License

Original code is provided under [Apache-2.0](LICENSE). Third-party components retain their own licenses.
