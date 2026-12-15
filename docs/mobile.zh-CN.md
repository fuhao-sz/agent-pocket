# 手机安装与配对图解

[返回项目主页](../README.zh-CN.md) · [English](mobile.md)

第一次用手机流量连接时，在电脑和手机上各装一次 Tailscale。Agent Pocket 在电脑上运行，手机通过浏览器添加到主屏幕。**只配对自己的可信设备**，配对后手机可以读取会话、发送任务并使用电脑上的账号额度。

## 1. 在 Windows 电脑上准备好二维码

1. 在 Windows 10/11 x64 下载 [Agent Pocket 标准版](https://github.com/fuhao-sz/agent-pocket/releases/latest/download/AgentPocket-Windows-x64.zip)。完整解压后，双击带齿轮的 `install.cmd` 选择安装位置，或双击 `AgentPocket.exe` 直接运行。
2. 打开「设备 → 安装助手」，安装并登录 [Codex](https://developers.openai.com/codex/cli/) 或 [Claude Code](https://code.claude.com/docs/en/setup)。点 **一键安装推荐组件**，按系统提示确认。无需语音时可单独安装 [Tailscale](https://tailscale.com/download/windows)。在系统托盘打开 Tailscale 登录并连接。

<img src="assistant-zh.png" width="610" alt="电脑端安装助手，选择推荐组件并展开手机安装助手">

展开「手机安装助手」用手机扫码下载 Tailscale。安卓无法访问下载站时，点「用电脑下载 APK」，在可信 Wi-Fi 下选「仅局域网」，核对证书指纹后按第 3 步配对，再从手机「设备 → 我的电脑」下载。切换网络模式会断开原连接。

在电脑「设备」页找到「连接手机」，点 **开启远程访问**。出现「Tailscale 私网 · 等待配对」后保留这个页面。使用手机流量需要用这个私网地址配对。

<img src="connect-zh.png" width="610" alt="电脑端连接手机面板，开启远程访问后显示二维码、8 位配对码和生成新码按钮">

图中已隐藏连接信息。请扫自己电脑上的二维码，不要分享真实地址、二维码或配对码。

## 2. 按手机系统安装 Tailscale

- **安卓**　打开 [Tailscale 安卓下载页](https://tailscale.com/download/android)。没有 Google Play 时，打开 [官方 APK 列表](https://pkgs.tailscale.com/stable/#android)，在 Android 栏选择 `tailscale-android-universal-版本号.apk`。
- **iPhone**　打开 [App Store](https://apps.apple.com/us/app/tailscale/id1470499037?ls=1) 或 [Tailscale iOS 官网](https://tailscale.com/download/ios)。如果跳到商店首页，在 App Store 搜索 Tailscale。应用是否上架取决于账号所在地区。

手机登录与电脑相同的 Tailscale 私网，按系统提示允许 VPN 连接。打开 Tailscale，确认能看到自己的电脑并且双方在线。

## 3. 扫码，先添加到主屏幕，再配对

用手机相机扫电脑上的二维码。如果在聊天应用的内置浏览器中打开，请切换到下面的系统浏览器。

| 手机 | 添加到主屏幕 |
| --- | --- |
| 安卓 | Chrome 右上角「⋮」→「安装应用」或「添加到主屏幕」 |
| iPhone | Safari「分享」→「添加到主屏幕」→「添加」 |

回到主屏幕，点新出现的 **Agent Pocket** 图标。输入电脑当前显示的 **8 位配对码**，点「连接电脑」。这样可以避免浏览器与主屏幕应用分别要求配对。

<img src="pair-zh.png" width="310" alt="手机配对界面，输入电脑显示的配对码后点连接电脑">

配对码 5 分钟内有效，只能使用一次。已过期或要连接另一部手机时，在电脑点「生成新码」。如手机丢失，在电脑「设备 → 已配对设备」中撤销授权。

## 4. 确认外出也能连接

关闭手机 Wi-Fi，保持移动数据和 Tailscale 开启。从主屏幕重新打开 Agent Pocket，刷新后检查电脑名和最近的会话。无需发送付费任务。电脑要保持开机、联网、未睡眠，Agent Pocket 服务也要保持运行。

- **扫码后打不开**　检查两端的 Tailscale 是否在线，确认扫的是「Tailscale 私网」下的二维码。如果之前用过「仅局域网」，重新开启远程访问并用新地址添加主屏幕图标。
- **能看到配对页但连不上**　确认配对码来自同一台电脑，重新生成后再输入。

## 5. 需要锁屏提醒时再开启通知

在手机「设备」页点 **开启手机推送**，允许通知后点「发送测试通知」。iPhone 需要 iOS 16.4 或以上，并从主屏幕图标打开。收到测试通知就可以了。

<img src="alerts-zh.png" width="340" alt="安卓手机推送面板，上方是开启手机推送，下方是可选的 ntfy 备用通道">

**安卓收不到推送时**，可用 [ntfy 官方下载页](https://ntfy.sh/#subscribe) 或 [官方 APK 发布页](https://github.com/binwiederhier/ntfy-android/releases/latest)。没有 Google Play 时，展开 Assets，选择以 `-fdroid-release.apk` 结尾的文件，跳过 `debug` 版本。

安装后允许通知及后台运行。在 Agent Pocket 里展开「安卓备用通道 · ntfy」，点「启用私网通知」→「打开 ntfy 订阅」。在 ntfy 确认订阅，使用 JSON over HTTP 并开启即时投递。返回 Agent Pocket 点「测试私网通知」。请保密订阅链接，保留一个有效的通知通道即可。
