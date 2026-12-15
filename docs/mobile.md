# Set up Agent Pocket on your phone

[Project home](../README.md) · [中文图解](mobile.zh-CN.md)

For access over mobile data, install Tailscale on both the PC and phone. Agent Pocket runs on Windows. Add its web app to your phone's home screen. **Pair only trusted devices.** A paired phone can read conversations and run tasks using the PC's accounts and quota.

## 1. Get a QR code on Windows

1. [Download Agent Pocket Lite for Windows 10/11 x64](https://github.com/fuhao-sz/agent-pocket/releases/latest/download/AgentPocket-Windows-x64.zip). Extract the entire ZIP. Double-click `install.cmd` to choose a folder or run `AgentPocket.exe` directly.
2. Choose **EN** and open **Devices → Setup assistant**. Install and sign in to [Codex](https://developers.openai.com/codex/cli/) or [Claude Code](https://code.claude.com/docs/en/setup). Click **Install recommended** or install only [Tailscale for Windows](https://tailscale.com/download/windows) if you don't need Chinese dictation. Sign in to Tailscale from the system tray.

<img src="assistant-en.png" width="610" alt="The setup assistant shows available components and a QR code to install Tailscale on a phone">

Expand **Phone setup** and scan the download code. If the Android download site is unreachable, choose **Get APK on PC**. On trusted Wi-Fi, select **LAN only**, verify the certificate fingerprint, pair as in step 3 and download from **Devices → Computers** on your phone. Changing network mode disconnects the current link.

Open **Devices → Connect a phone → Enable remote access**. Leave the page open when the Tailscale network is ready to pair. Use this private address for mobile data.

<img src="connect-en.png" width="610" alt="The PC displays a QR code and an eight-digit code after you enable remote access">

The connection details are hidden here. Scan the code on your own PC. Keep the private address, QR code and pairing code to yourself.

## 2. Connect your phone to Tailscale

- **Android** · [Get Tailscale for Android](https://tailscale.com/download/android). Without Google Play, open the [official APK list](https://pkgs.tailscale.com/stable/#android) and choose the Android file named `tailscale-android-universal-<version>.apk`.
- **iPhone** · Open the [App Store](https://apps.apple.com/us/app/tailscale/id1470499037?ls=1) or [Tailscale for iOS](https://tailscale.com/download/ios). If the store opens its home page, search for Tailscale. Availability varies by region.

Join the same Tailscale network as the PC and allow the VPN connection when prompted. Check that the PC appears online in Tailscale on your phone.

## 3. Scan, add to your home screen and pair

Scan the QR code with your phone camera. If the link opens inside another app, switch to the browser below.

| Device | Add Agent Pocket |
| --- | --- |
| Android | Chrome → ⋮ → Install app or Add to Home screen |
| iPhone | Safari → Share → Add to Home Screen → Add |

Open **Agent Pocket** from the new icon before pairing. The home screen app can have its own sign-in state. Tap **EN** if needed. Enter the current **eight-digit code** from your PC and tap **Connect**.

<img src="pair-en.png" width="310" alt="Enter the code from your PC in the pairing field, then tap Connect">

Each code works once within five minutes. Select **New code** on the PC if it expired or you want to pair another phone. Revoke a lost phone from the paired devices list on the PC.

## 4. Check access over mobile data

Turn off Wi-Fi on the phone. Keep mobile data and Tailscale connected. Reopen Agent Pocket from the home screen, refresh and check the PC name and recent conversations. This check requires no paid task. Keep your PC awake, online and running Agent Pocket.

- **Page won't open** · Confirm that both devices are online in Tailscale and that you scanned the Tailscale QR code. If you used LAN only, enable remote access and add the new address to the home screen.
- **Pairing fails** · Generate a fresh code on the PC that displayed the QR code.

## 5. Optional lock screen notifications

On your phone, open **Devices → Enable phone push**, allow notifications and tap **Send test**. On iPhone, open the home screen app on iOS 16.4 or later. If the alert arrives, you're done.

<img src="alerts-en.png" width="340" alt="Android notification settings with the Enable phone push button and optional ntfy fallback">

**Android fallback** · If browser push fails, [get ntfy](https://ntfy.sh/#subscribe) or open its [official APK releases](https://github.com/binwiederhier/ntfy-android/releases/latest). Without Google Play, expand Assets and choose the file ending in `-fdroid-release.apk`. Skip debug builds.

Allow notifications and background activity. In Agent Pocket, expand **Android fallback · ntfy → Enable private alerts → Subscribe in ntfy**. Confirm in ntfy with JSON over HTTP and instant delivery enabled. Return to Agent Pocket and tap **Test private alerts**. Keep the subscription link private and use one working channel to avoid duplicate alerts.
