# FM-1 固件安装器

适用于 M-VAVE FM-1 的 Windows 便携固件管理器。支持 28 款固件的发布版本检查、图片预览、完整闪存备份及恢复。固件和预览图按需从公开来源下载。

## 使用

1. 从 [GitHub Releases](https://github.com/huangluzhi/fm1-installer/releases) 下载 Windows x64 ZIP，解压整个文件夹，打开 `FM1 Installer.exe`。
2. 通过 USB 数据线连接一台 FM-1。选择固件并检查兼容性。点预览图可放大，首次加载需要联网。
3. 点击 **安装最新版**。程序先校验固件、检查设备和闪存，再备份、刷写、验证并重启。刷写期间保持供电和 USB 连接。

通过 **备份与日志** 打开本地数据目录。恢复时选择同一台设备的完整备份，并保留相邻的 JSON 元数据。某些固件需按作者指引进入 USB 下载模式。新闪存兼容性未经确认时，安装按钮会禁用。通过界面可打开作者发布页。

首版已验证 Windows EXE 启动、固件包和模拟安装流程。实机刷写与恢复仍待验证。

## 本地开发与打包

使用 Windows x64 和 Python 3.11。

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-build.txt
.\.venv\Scripts\python.exe -m unittest -v
.\.venv\Scripts\python.exe build.py
```

`build.py` 校验并提取固定版本的 M-Flasher，生成便携 ZIP 和 SHA-256，最后解压并启动成品 EXE 验收。成品在 `dist/`。开发时可把上游 Windows 版 `M-Flasher.exe` 放在 `backend/`，然后执行 `python app.py`。

- `app.py` 负责 UI、预览和安装状态。
- `sources.py` 负责发布源、版本、缓存和包校验。
- `device.py` 负责设备检测、备份和刷写。

项目源码采用 [MIT](LICENSE)。固件、图片、目录元数据和打包组件各按其来源及许可使用。参见 [第三方说明](THIRD_PARTY.md)。
