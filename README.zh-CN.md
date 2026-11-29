<div align="center">

# FM‑1 固件安装器

**适用于 M‑VAVE FM‑1 的 Windows 便携固件管理器。**

[![下载 Windows x64](https://img.shields.io/badge/Download-Windows%20x64-2ea87d?style=for-the-badge&logo=github)](https://github.com/huangluzhi/fm1-installer/releases/latest)
[![自动化测试](https://github.com/huangluzhi/fm1-installer/actions/workflows/test.yml/badge.svg)](https://github.com/huangluzhi/fm1-installer/actions/workflows/test.yml)
[![MIT 许可](https://img.shields.io/badge/License-MIT-72e1b7)](LICENSE)

[English](README.md) · **简体中文**

</div>

[![Windows 实屏，版本检查已完成，右侧显示 OP dream 1.2.3 的固件预览](docs/images/installer.png)](docs/images/installer.png)

想看单个固件的预览图，可以打开 [OP dream 的固件页面](https://thefirmwarehub.com/firmware/opdream/)。

## 能做什么

| 功能 | 用法 |
| --- | --- |
| **浏览 29 个固件条目** | 检查作者发布的最新版本，查看发布源，点击预览图可放大。包含 [FM Lab](https://github.com/jsmith13/fm_lab)。 |
| **检查闪存兼容性** | 刷写前识别设备。新闪存兼容性未确认时，安装按钮会禁用。 |
| **备份后再刷写** | 程序校验固件包、保存完整闪存备份、刷写、验证并重启。 |

## 快速开始

1. 从 [Releases](https://github.com/huangluzhi/fm1-installer/releases/latest) 下载 Windows x64 ZIP，解压整个文件夹，打开 `FM1 Installer.exe`。
2. 用 USB 数据线连接一台 FM‑1。选择固件并检查兼容性。预览图首次加载需要联网，之后使用本地缓存。
3. 点 **安装最新版**。刷写期间保持供电和 USB 连接，等设备重启。

通过 **备份与日志** 打开本地数据目录。恢复时选择同一台设备的完整备份，并保留相邻的 JSON 元数据。某些固件需按作者指引进入 USB 下载模式。

> **验证范围**：已验证 Windows EXE 启动、固件包和模拟刷写流程。实机刷写与恢复仍待验证。

## 本地开发与打包

使用 Windows x64 和 Python 3.11。

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-build.txt
.\.venv\Scripts\python.exe -m unittest -v
.\.venv\Scripts\python.exe build.py
```

`build.py` 校验固定版本的 M‑Flasher，生成便携包，解压并启动成品 EXE 验收，再将 ZIP 和 SHA‑256 校验文件写入 `dist/`。从源码运行时，可把上游 Windows 版 `M-Flasher.exe` 放到 `backend/`，再执行 `python app.py`。

| 文件 | 职责 |
| --- | --- |
| [`app.py`](app.py) | 界面、图片预览和安装进度 |
| [`sources.py`](sources.py) | 查找发布版本、缓存和包校验 |
| [`device.py`](device.py) | 设备检测、备份和刷写 |

[贡献指南](CONTRIBUTING.md) · [变更记录](CHANGELOG.md) · [第三方说明](THIRD_PARTY.md) · [MIT 许可](LICENSE)
