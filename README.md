# 拾光下载 · PickFlow

基于开源项目 [MoyerZhang-Claude/link-downloader](https://github.com/MoyerZhang-Claude/link-downloader)（commit `55027f1f05deae12796dea7dd0111db15f23f673`，GPL-3.0）改造与安全加固的自用版本，与原版完全独立，可在同一台电脑或同一部手机上共存。

把分享链接粘贴进来，就能下载里面的视频、图片和文件。抖音、B站、YouTube、X 等上千个网站，百度、夸克、123云盘、Mega、PikPak 等网盘，还有磁力链接、BT 种子、Telegram 频道/群组都行。纯本地运行、免主账号登录门槛。

**[下载最新版](https://github.com/An-Banyu/pickflow/releases/latest)** · [新手帮助](使用文档/新手帮助.md) · [功能说明](使用文档/功能说明.md) · [改造与开源声明 (NOTICE)](NOTICE)

## 相对原版的改造与加固

- **独立品牌与同机共存**：
  - 电脑版名称「拾光下载」（`PickFlow.exe`），数据目录独立为 `%APPDATA%\PickFlow`，默认保存至 `下载\拾光下载`，独立进程锁与安装 ID，不与原版冲突。
  - 安卓版包名独立为 `com.anbanyu.pickflow`，默认保存至 `下载/拾光下载`，使用独立签名密钥与自适应图标（深海蓝渐变 + 极简折纸下载标）。
  - 自动更新源指向 `An-Banyu/pickflow` Releases，移除原版写死的第三方下载镜像地址，未配置镜像时直连 GitHub Releases 下载并校验 SHA-256。
- **5 项安全加固**：
  1. `app/secure_store.py` 默认 Fail-Closed：无可用加密后端（Windows DPAPI 或 Android Keystore）时 `protect()` 直接抛出 `OSError`，禁止降级写明文 `VDS0`；`unprotect()` 默认拒绝明文格式 `MAGIC_PLAIN (VDS0)`。
  2. `pan/internal/account/protect_other.go` 默认 Fail-Closed：非 Windows 平台未注入 `PAN_ENGINE_KEY` 时拒绝明文落盘（Android 端通过 Android Keystore + `PAN_ENGINE_KEY` 走 AES-256-GCM 正常运行）。
  3. Android `network_security_config.xml` 默认禁止明文 HTTP（`<base-config cleartextTrafficPermitted="false" />`）。
  4. `app/extractors.py` 为全局抖音缓存 `_douyin_items` 与 `_douyin_visitor` 增加互斥锁保护，消除并发竞态。
  5. Android 正式版使用仓库外部独立个人签名证书打包（私钥不入库）。

## 下载与安装

打开 [发布页](https://github.com/An-Banyu/pickflow/releases/latest)，按设备选择：

| 你用的是 | 下载这个 | 怎么装 |
| --- | --- | --- |
| Windows 10 / 11 电脑（推荐） | `PickFlow-x.x.x-windows-setup.exe` | 双击安装，无需管理员权限。装好后从桌面或开始菜单打开「拾光下载」 |
| Windows 电脑，不想安装 | `PickFlow-x.x.x-windows.zip` | **解压整个文件夹**，双击里面的 `PickFlow.exe` |
| 安卓手机（Android 10+，arm64） | `PickFlow-x.x.x-android.apk` | 下载后点击安装（若提示允许未知应用，在设置中开启后返回安装） |

## 本地开发与构建

- **电脑版源码启动**：在项目根目录准备 Python 3.13 `.venv`、Go 1.27+ 与 `ffmpeg/` 后，运行 `启动.bat`（或 `.venv\Scripts\pythonw.exe main.py`）。
- **电脑版测试与打包**：
  - 单元测试：`.venv\Scripts\python.exe tools\test_core_offline.py`、`tools\test_app_update.py`、`tools\test_security_hardening.py`；`pan\` 目录运行 `go test -tags nowebtorrent,purego_utp ./...`。
  - 打包：`打包.bat`（生成 `dist\拾光下载\PickFlow.exe` 及免安装 zip / Inno Setup 安装包）。
- **安卓版打包**：在 `android\local.properties` 配置 `sdk.dir` 与 `chaquopy.buildPython`，并在仓库外配置签名密钥后，于 `android\` 目录运行 `.\gradlew.bat assembleRelease`。
- **Telegram 首次使用说明**：开源源码包不包含内置 Telegram `api_id` / `api_hash`。首次登录 Telegram 时，可在登录窗口「API 凭据」填入自己在 [my.telegram.org](https://my.telegram.org) 申请的 `api_id` 与 `api_hash`（或编译前写入 `pan\internal\provider\telegram\builtin\api.txt`，该文件不进 Git）。

## 开源许可与致谢（GPL-3.0）

- 本项目遵循 [GNU 通用公共许可证第 3 版（GPL-3.0）](LICENSE) 开源。
- **上游归属**：本项目基于 [MoyerZhang-Claude/link-downloader](https://github.com/MoyerZhang-Claude/link-downloader)（commit `55027f1f05deae12796dea7dd0111db15f23f673`，Copyright (C) 2026 MoyerZhang-Claude，GPL-3.0）改造而来，完整保留原许可证与归属声明（详见 [NOTICE](NOTICE)）。
- 第三方组件各自遵循其开源协议：yt-dlp（Unlicense）、FFmpeg（LGPL / GPL）、PySide6 / Qt（LGPL-3.0）、anacrolix/torrent（MPL-2.0）、gotd/td（MIT）、Chaquopy（MIT）、ZXing / zxing-cpp（Apache-2.0）。
- **免责声明**：本工具仅供技术研究、学习及个人合法内容备份使用，严禁用于侵权下载或商业非法用途，本软件按“现状”提供，不附带任何担保。
