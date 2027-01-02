# CueTall

**想看电影？Cue 一下就好 —— 在豆瓣点一下「想看」，或按一下 iPhone 侧键，自动把 4K UHD / 杜比视界蓝光原盘收进你的私人影院海报墙。支持 115 与百度网盘（实验性）离线入库。**

> CueTall 是基于 Cue 的独立维护分支，当前版本重点新增并维护百度网盘（实验性）离线入库与内置图片验证码处理。

[![Release](https://img.shields.io/github/v/release/Tony-hnv/CueTall?style=flat-square&label=Release&color=c27c38)](https://github.com/Tony-hnv/CueTall/releases/latest)
[![Platform](https://img.shields.io/badge/Platform-macOS%20arm64%20%7C%20Windows%20x64%20%7C%20fnOS%20x86_64%20%7C%20Android-4a4a4a?style=flat-square)](#当前产物与运行方式)
[![百度网盘](https://img.shields.io/badge/百度网盘-实验性离线入库-06A7FF?style=flat-square)](#百度网盘离线入库实验性)
[![License](https://img.shields.io/github/license/Tony-hnv/CueTall?style=flat-square&color=3a3a3a)](./LICENSE)

[当前产物](#当前产物与运行方式) · [macOS](#macos-桌面版) · [Windows](#windows-便携版) · [fnOS](#fnos-原生套件) · [Android](#android-客户端) · [从源码运行](#从源码运行) · [百度网盘支持](#百度网盘离线入库实验性) · [常见问题](#常见问题)

![CueTall — 3D 弧形海报流主舞台与中心海报下方剧情、类型、豆瓣 / IMDb 评分](./docs/assets/hero-cue-live.webp)

---

## 为什么做 CueTall

传统 NAS 家庭影院自动化方案门槛极高：求 PT 站邀请码、凑月底上传量考核保号、维护容易失效的 Jackett / Prowlarr 索引器、配置复杂的 MoviePilot / NAStool 容器链路与 CloudDrive2 挂载。

**CueTall 把中间繁琐的运维环节砍掉，做成开箱即用的本地私人影音自动化入口：**

- **开箱即搜，免 PT 邀请码免配索引器**：打开即见 120Hz 弹簧物理 3D 弧形海报流舞台与搜索栏，自动解析 `4K UHD`、`REMUX 无损原盘`、`杜比视界 (Dolby Vision)`、`杜比全景声 (Atmos)`、`HDR10+`、`中文字幕` 结构化标签与体积；高阶玩家也可随时接入私有 AList / OpenList / JSON 源。
- **中心海报下方影片资料**：自动展示当前影片的剧情简介、影片类型、豆瓣评分与 IMDb 评分，随 Cover Flow 中心海报切换更新；资料缺失时显示占位提示，不伪造评分。
- **豆瓣「想看」无感自动追更**：填入豆瓣主页链接（首次仅建立历史基线，不误下旧片），之后手机刷豆瓣点一下「想看」，后台自动挑选最优 4K 版本入库。
- **115 网盘原生扫码离线秒存**：手机 115 App 扫码直连自动创建离线下载任务，配合飞牛影视、极影视、绿联影视中心、VidHub、Infuse、Emby、Jellyfin、Plex 自动刮削中文海报墙、演职员表与字幕。
- **百度网盘离线入库（实验性）**：支持通过浏览器 Cookie（`BDUSS` + `STOKEN`）绑定百度网盘，自动把磁力任务提交到指定目录（默认 `/Cue影音`）；内置图片验证码处理，遇到百度风控要求验证码时直接在任务列表中输入图中字符并继续提交。该能力使用非官方网页接口，可能受百度接口调整或账号风控影响，建议使用单独的百度网盘账号。
- **无 NAS / 无网盘同样可用**：一键切换为「纯复制磁力」模式，直接输出去重后的高清磁力链接交由本地 qBittorrent、Transmission、Aria2 或迅雷下载。

---

## 当前产物与运行方式

| 产物 | 文件名 | 说明 | 获取方式 |
| --- | --- | --- | --- |
| macOS DMG | `CueTall-Mac-v2.1.0.dmg` | macOS 12+，Apple Silicon（arm64），约 38 MB | [下载](https://github.com/Tony-hnv/CueTall/releases/download/v2.1.0/CueTall-Mac-v2.1.0.dmg) |
| Windows 便携包 | `CueTall-Windows-x64-v2.1.0.zip` | Windows 10/11 x64，内置 Python 3.12 与 `CueTall.exe` 系统托盘启动器，约 29 MB | [下载](https://github.com/Tony-hnv/CueTall/releases/download/v2.1.0/CueTall-Windows-x64-v2.1.0.zip) |
| fnOS 套件 | `CueTall-fnOS-x86_64-v2.1.0.fpk` | 飞牛 fnOS x86_64 原生套件，应用名 `CueTall`，内置 Linux 离线依赖，约 22 MB | [下载](https://github.com/Tony-hnv/CueTall/releases/download/v2.1.0/CueTall-fnOS-x86_64-v2.1.0.fpk) |
| Android 客户端 | `CueTall-Android-v2.1.0.apk` | Android 7.0+，连接 CueTall 服务的 WebView 客户端，约 22 KB | [下载](https://github.com/Tony-hnv/CueTall/releases/download/v2.1.0/CueTall-Android-v2.1.0.apk) |
| 源代码 | 本仓库 | Python 3.11+，支持本机运行或其他平台自行构建 | [查看源码](#从源码运行) |

> v2.1.0（V2.1）当前 Release 提供 macOS、Windows、fnOS、Android 四个平台的安装包；其中 Windows / fnOS 已由 GitHub Actions 基于最新 `main` 重新构建并覆盖发布，内置最新后端（含中心海报下方剧情、类型与豆瓣 / IMDb 评分），Android 为重新构建的 WebView 客户端，macOS 为 Apple Silicon 原生 arm64 构建。
>
> 命名说明：所有平台资产与应用名均统一为仓库名 `CueTall`（包括 fnOS 应用标识 `cuetall` / 显示名 `CueTall`、Windows 的 `CueTall.exe`、macOS 的 `CueTall.app` 与 Android 的 `CueTall` 客户端）；当前 Release 仅提供 `CueTall` 命名资产。

### macOS 桌面版

无需打开终端，也无需安装 Python，下载 `.dmg` 拖入 `Applications` 双击即可常驻右上角菜单栏并自动打开主界面：

- **下载安装包**：[下载 `CueTall-Mac-v2.1.0.dmg`](https://github.com/Tony-hnv/CueTall/releases/download/v2.1.0/CueTall-Mac-v2.1.0.dmg)
- **系统要求**：macOS 12 及以上，Apple Silicon（arm64）
- **本版更新**：中心海报下方展示剧情简介、影片类型、豆瓣评分与 IMDb 评分；应用与界面品牌统一为 `CueTall`。
- **安装使用**：打开 DMG 后将 `CueTall.app` 拖入 `Applications`，拖入后双击即可常驻菜单栏并自动打开主界面。
- **签名说明**：本安装包为本地 ad-hoc 签名，未做 Apple 公证；若首次启动被系统拦截，请到「系统设置 → 隐私与安全性」中允许打开，或右键选择「打开」。

### Windows 便携版

`CueTall-Windows-x64-v2.1.0.zip` 是 Windows x64 便携包，内置 Python 3.12 运行时和 `CueTall.exe` 系统托盘启动器，解压后即可运行。

- **下载安装包**：[下载 `CueTall-Windows-x64-v2.1.0.zip`](https://github.com/Tony-hnv/CueTall/releases/download/v2.1.0/CueTall-Windows-x64-v2.1.0.zip)
- **系统要求**：Windows 10 / 11 x64
- **使用方法**：解压 ZIP 后运行 `CueTall\CueTall.exe`，托盘程序会自动启动本地服务并打开主界面
- **签名说明**：当前包未使用商业代码签名证书；首次运行若被 SmartScreen 拦截，请确认文件来源后选择继续运行

### fnOS 原生套件

`CueTall-fnOS-x86_64-v2.1.0.fpk` 是飞牛 fnOS 原生离线套件，应用名为 `CueTall`，内置 Linux x86_64 离线 wheels 与 pip 引导包；在飞牛桌面「应用中心 → 手动安装」上传 `.fpk` 即可安装，安装后在桌面生成 `CueTall` 应用图标。

- **下载安装包**：[下载 `CueTall-fnOS-x86_64-v2.1.0.fpk`](https://github.com/Tony-hnv/CueTall/releases/download/v2.1.0/CueTall-fnOS-x86_64-v2.1.0.fpk)
- **系统要求**：飞牛 fnOS x86_64，需已安装并启用 `python312` 应用
- **服务端口**：默认 `8766`；安装后可在浏览器访问 `http://飞牛局域网IP:8766`

### Android 客户端

`CueTall-Android-v2.1.0.apk` 是 CueTall 的 Android WebView 客户端，后端仍运行在 macOS / fnOS / Windows 或其他电脑上；手机需与运行 CueTall 的设备处于同一局域网，或填写可访问的 HTTPS 地址。

- **下载安装包**：[下载 `CueTall-Android-v2.1.0.apk`](https://github.com/Tony-hnv/CueTall/releases/download/v2.1.0/CueTall-Android-v2.1.0.apk)
- **系统要求**：Android 7.0 及以上；当前由 GitHub Actions 以 debug 签名构建，适合个人侧载安装
- **连接方式**：首次启动填写 CueTall 服务地址，例如 `http://192.168.1.10:8766`；已配置反向代理时可填写 `https://` 地址
- **客户端能力**：支持刷新、更换服务器、网页返回、导入配置时选择文件；下载链接会交给系统浏览器处理

### 从源码运行

需要 Python 3.11+：

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.lock
pip install --no-deps .
cinebridge serve --host 0.0.0.0 --port 8766
```

启动后浏览器打开 `http://127.0.0.1:8766`（其他设备访问 `http://你的局域网IP:8766`）。

---

## 核心界面与海报墙联动思路

### 4K 高清去重检索

输入片名或点击中心海报，自动归并去重并标注 `4K UHD`、`REMUX 无损`、`杜比视界`、`全景声`、`中文字幕` 与体积，支持按 `4K` / `1080P` 一键筛选：

![CueTall 4K 高清片源结构化检索界面与百度网盘离线入库入口](./docs/assets/preview-search-4k.webp)

### 首次打开只需配两步

1. **绑定豆瓣「想看」**：粘贴你的豆瓣个人主页链接（支持网页 URL、手机豆瓣 App 分享文本或豆瓣 ID），也可跳过直接当搜片台使用。
2. **选择影片去向**：有 115 网盘选「扫码绑定 115」（默认存入 `/Cue影音`）；有百度网盘选「百度网盘（实验性）」填写 `BDUSS` / `STOKEN`；无网盘选「纯复制磁力」。

![CueTall 本地设置与影片去向引导：115 网盘、百度网盘（实验性）与纯复制磁力](./docs/assets/preview-settings-setup.webp)

### 百度网盘离线入库（实验性）

CueTall 在 115 之外也支持百度网盘离线入库：

1. 打开「**设置**」，选择「**百度网盘（实验性）**」；
2. 填入浏览器 Cookie 中的 **BDUSS** 与 **STOKEN**，按需填写账号备注和入库目录（默认 `/Cue影音`）；
3. 之后在 CueTall 中选片入库，磁力任务会通过百度网盘离线下载提交到指定目录。

- **内置图片验证码**：百度要求验证码时，任务会进入「**需要验证码**」状态，CueTall 直接在任务列表展示验证码图片与输入框，输入图中字符并提交即可继续，不需要跳转百度网页；输入错误会自动刷新验证码，也可以点「换一张」重新申请。
- **凭据本地加密**：BDUSS / STOKEN 仅保存在本机加密数据目录，不进入日志、诊断信息或状态缓存；验证码挑战只保存在进程内存中，不落盘。
- **实验性说明**：该能力基于百度网盘非官方网页接口，百度可能随时调整接口或触发账号风控；CueTall 不会绕过验证码。若百度要求滑块、短信验证或接口失效，请改用 115 扫码离线、CD2 挂载或纯复制磁力，并优先使用单独的百度网盘账号。

### 怎么把网盘接进海报墙播放器

CueTall 负责把电影自动提交到你 115 或百度网盘的指定文件夹（默认 `/Cue影音`），播放端只需要把该目录挂进你的影视软件即可出海报墙：

- **115 网盘**：在支持 115 挂载的 NAS、电脑或播放器中添加 `/Cue影音` 目录，例如飞牛影视、极影视、绿联影视中心、VidHub、Infuse、Emby、Jellyfin、Plex；具体挂载方式取决于你的设备生态。
- **百度网盘（实验性）**：CueTall 完成离线提交后，可在支持 **CloudDrive2 / OpenList / AList** 的环境中把百度网盘的 `/Cue影音` 挂载为本地目录，再加入飞牛影视、极影视、绿联影视中心、Emby、Jellyfin 或 Plex 媒体库自动刮削；具体可用的挂载方式取决于你的 NAS 系统与播放器。

---

## iPhone 侧键识屏自动入库

刷短视频、看影评文章或聊天截图看到感兴趣的电影画面时，无需切出去打字搜片：

1. 在同一 Wi-Fi 下用 iPhone Safari 打开 `http://你的设备局域网IP:8766`；
2. 点击右上角「**设置 → 下载 iPhone 识屏快捷指令**」（快捷指令源文件位于仓库 `cinebridge/shortcuts/cue.shortcut`）；
3. 将该快捷指令绑定到 **iPhone 操作按钮（Action Button）** 或「设置 → 辅助功能 → 触控 → **轻点背面两下**」。

此后看到任意电影画面按一下侧键，自动截屏识片并推回你的 CueTall 队列收好 4K 资源。

---

## 开发与文档

CueTall 采用纯 Python（FastAPI + SQLite + 原生无构建前端）架构，仓库内提供以下开发文档：

- [AGENTS.md](./AGENTS.md)：AI 开发契约与代码约定
- [docs/ARCHITECTURE.md](./docs/ARCHITECTURE.md)：系统架构说明
- [docs/CLOUD-GATEWAY.md](./docs/CLOUD-GATEWAY.md)：云端网关协议
- [docs/PROTOCOLS.md](./docs/PROTOCOLS.md)：协议说明

---

## 常见问题

- **百度网盘怎么绑定？和 115 有什么区别？**
  在「设置 → 百度网盘（实验性）」填入浏览器 Cookie 中的 `BDUSS` 和 `STOKEN` 即可，不需要扫码。与 115 一样，CueTall 会把磁力离线任务提交到指定目录；区别是百度网盘走非官方网页接口，可能触发验证码或账号风控。遇到验证码时，任务列表会显示图片验证码和输入框，输入后继续提交；如百度改为滑块 / 短信验证或接口失效，请改用 115、CD2 或纯复制磁力。
- **为什么百度网盘「云下载」里没有记录？**
  任务需要先在 CueTall 中完成提交。如果任务状态显示「需要验证码」，说明百度尚未接受 `add_task`，此时云下载列表为空是正常的；在 CueTall 任务列表输入验证码并提交成功后，百度网盘云下载才会出现对应记录。
- **没有 NAS，只有 Mac 能玩吗？**
  可以。macOS 桌面版直接在本机运行即可，无需 NAS；CueTall 负责把影片提交到 115 或百度网盘，播放端使用支持挂载对应网盘的播放器或影视软件即可。
- **家里宽带没有公网 IP，能自动监测豆瓣「想看」吗？**
  可以。CueTall 采用本地主动出站轮询机制，纯内网运行无需公网 IP、无需内网穿透或路由器端口映射。
- **首次填入豆瓣主页，会把以前点的几百部「想看」一口气全下载吗？**
  不会。首次绑定只会建立历史片单基线（支持 1,500+ 条长片单分页对齐），只有绑定**之后**新点「想看」的电影才会触发自动入库；历史旧片可在「我的片单」里按需手动点选。
- **遇到报错怎么快速排查？**
  点击右上角「**设置 → 高级设置与 AI 排障 → 复制诊断给 AI**」，会生成一份自动剔除所有 Cookie、密码与令牌的脱敏诊断 JSON，发给任意 AI 即可定位。

---

## 隐私与安全

- 所有 115 登录态、百度网盘 `BDUSS` / `STOKEN`、私有源凭据与观影记录 `100%` 仅保存在你自己的设备本地数据目录（默认 `~/.local/share/cinebridge` 或容器 `/data`），经本机随机密钥 `Fernet (AES-128-CBC + HMAC-SHA256)` 加密存储。
- 百度网盘验证码挑战与输入状态仅保存在进程内存中，不写入数据库、状态缓存或诊断文件；CueTall 不会自动识别、绕过或破解验证码。
- **局域网免密与外网自动挡门**：本机、家庭局域网与 Tailscale 组网默认零密码直开；来自公网 IP 或外部域名的远程访问默认自动拦截保护，如需远程使用可在局域网「设置 → 外网访问保护」开启个人访问密码。
- 零遥测、零个人数据上传。安全策略详见 [`SECURITY.md`](./SECURITY.md)。

## 免责声明

- **技术中立工具定位**：CueTall 是一款运行于用户自有设备上的开源本地媒体库自动化管理工具，不提供任何在线播放或公共搜索网站，亦不托管、不存储、不制作、不分发任何音视频文件或种子文件。
- **第三方索引与用户责任**：检索功能仅作为客户端网络协议转换接口，所有检索结果均源自第三方公开网络索引，项目开发者不对任何第三方内容的来源、完整性或合法性背书。
- **合法合规使用**：本软件仅供个人技术学习与研究，以及管理用户本人合法享有著作权或属于公有领域（Public Domain / Creative Commons）的媒体内容。严禁将本软件用于任何商业用途或侵犯他人知识产权的行为，因不当使用产生的一切法律责任均由使用者自行承担。请尊重知识产权，支持正版影视作品。

## License

基于 [Apache License 2.0](./LICENSE) 开源。开发文档详见 [`AGENTS.md`](./AGENTS.md)、[`docs/ARCHITECTURE.md`](./docs/ARCHITECTURE.md) 与 [`docs/CLOUD-GATEWAY.md`](./docs/CLOUD-GATEWAY.md)。
