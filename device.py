from __future__ import annotations

import re
import subprocess
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from sources import hash_bytes, read_json, v15_release


OLD = "0x856014"
NEW = "0xB36014"
FLASH_SIZE = 1024 * 1024
RECOVERY = "https://thefirmwarehub.com/tools/rescue/"


@dataclass(frozen=True)
class Device:
    path: str
    model: str
    flash: str
    firmware: str
    unit: str

    @property
    def stock(self):
        result = re.fullmatch(r"FM-1[ _]0*(\d+)\s*\(stock\)", self.firmware, re.I)
        version = int(result[1]) if result else 0
        return version if 0 < version < 100 else None


def compatible(release, chip):
    if chip not in (OLD, NEW):
        return False
    if chip == NEW:
        return release.chip == "both"
    return release.chip != "new-only"


def needs_stock(release, device):
    return (
        release.key == "viscera" and device.stock != 15 and "viscera" not in device.firmware.casefold()
        or release.key == "jiant" and device.stock not in (15, 16) and "jiant" not in device.firmware.casefold()
    )


class Flasher:
    def __init__(self, executable, root, display):
        self.executable = executable
        self.root = root
        self.display = display
        self.path = None
        self.log_path = None

    def start_log(self):
        directory = self.root / "logs"
        directory.mkdir(parents=True, exist_ok=True)
        self.log_path = directory / (datetime.now().strftime("%Y%m%d-%H%M%S-%f") + ".txt")

    def run(self, *args):
        if not self.executable.is_file():
            raise ValueError("安装器的 M-Flasher 组件缺失，请重新解压便携包")
        command = [str(self.executable), *map(str, args)]
        if self.log_path:
            with self.log_path.open("a", encoding="utf-8") as log:
                log.write("\n> " + subprocess.list2cmdline(command) + "\n")
        result = subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, encoding="utf-8", errors="replace",
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        output = result.stdout or ""
        if self.log_path:
            with self.log_path.open("a", encoding="utf-8") as log:
                log.write(output)
        if result.returncode:
            detail = next((line for line in reversed(output.splitlines()) if line.strip()), "请查看本机日志")
            raise ValueError("M-Flasher 操作失败：" + detail)
        return output

    def find(self):
        return [line.split("\t", 1) for line in self.run("find").splitlines() if "\t" in line]

    def read_device(self):
        connections = self.find()
        if len(connections) != 1:
            raise ValueError("请用数据线直连一台 FM-1，移除其他可刷写设备，然后重试")
        path = connections[0][0]
        if path == "midi":
            self.display("正在让 FM-1 进入 USB 下载模式…")
            try:
                self.run("download-mode")
            except ValueError as error:
                raise ValueError(
                    "当前固件未能进入下载模式。可按当前固件文档进入 USB 下载模式后重试。"
                    + "\n" + str(error)
                ) from error
            connections = self.find()
            if len(connections) != 1 or connections[0][0] == "midi":
                raise ValueError("未检测到唯一的 USB 下载设备")
            path = connections[0][0]
        self.path = path
        return self.info(path)

    def info(self, path):
        report = self.run("info", "--device", path)
        fields = dict(re.findall(r"^  (model|firmware|flash|unit id)\s{2,}([^\r\n]+)", report, re.M))
        model = fields.get("model", "").strip()
        if model.casefold() not in {"m-vave fm-1", "fm-1"}:
            raise ValueError("M-Flasher 未确认设备是 M-VAVE FM-1：" + (model or "型号未知"))
        chip = fields.get("flash", "").strip().lower()
        flash = "0x" + chip[2:].upper() if chip.startswith("0x") else ""
        if flash not in (OLD, NEW):
            raise ValueError("无法识别 FM-1 的闪存型号")
        unit = fields.get("unit id", "").strip().replace("–", "").replace("—", "")
        return Device(path, model, flash, fields.get("firmware", "").strip(), unit)

    def restart(self, device):
        output = self.run("restart", "--device", device.path)
        self.path = None
        if "on USB MIDI" not in output or "has not shown up" in output:
            raise ValueError("刷写工具未确认设备重新出现在 USB MIDI。请检查设备屏幕和日志。")

    def probe(self):
        prior = self.find()
        device = self.read_device()
        if prior[0][0] == "midi":
            self.restart(device)
        return device

    def backup(self, device):
        self.display("正在保存并复核 1 MiB 完整闪存备份…")
        directory = self.root / "backups" / datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        directory.mkdir(parents=True, exist_ok=False)
        self.run("backup", directory, "--device", device.path)
        paths = list(directory.glob("*.bin"))
        if len(paths) != 1:
            raise ValueError("完整备份未落盘")
        metadata = self.verify_backup(paths[0])
        original_unit = metadata.get("unit id")
        if device.unit and original_unit != device.unit:
            raise ValueError("备份来自不同的设备，刷写未启动")
        return paths[0]

    @staticmethod
    def verify_backup(path):
        data = path.read_bytes()
        metadata = read_json(path.with_suffix(".json"))
        if len(data) != FLASH_SIZE or metadata.get("sha256") != hash_bytes(data):
            raise ValueError("完整备份大小或 SHA-256 校验失败")
        return metadata

    def install(self, release, sources):
        self.start_log()
        self.display(f"正在校验 {release.version} 的刷机包…")
        target = sources.obtain(release)
        device = self.read_device()
        if not compatible(release, device.flash):
            self.restart(device)
            raise ValueError(f"当前闪存 {device.flash} 没有该版本的兼容记录")
        stock_needed = needs_stock(release, device)
        try:
            stock = sources.obtain(v15_release()) if stock_needed else None
            backup = self.backup(device)
        except (OSError, ValueError):
            try:
                self.restart(device)
            except (OSError, ValueError):
                pass
            raise
        if stock_needed:
            self.display("正在按作者指引写入原厂 V15…")
            device = self.write_firmware(device, stock, backup.parent, expected_stock=15)
            self.restart(device)
            time.sleep(1)
            staged = self.read_device()
            if staged.stock != 15 or staged.flash != device.flash or (device.unit and staged.unit != device.unit):
                raise ValueError("未确认同一台 FM-1 已运行 V15，目标固件尚未写入")
            device = staged
        self.display(f"正在刷写并校验 {release.version}。请保持供电和 USB 连接。")
        result = self.write_firmware(device, target, backup.parent,
                                     expected_stock=int(release.version[1:]) if release.key in {"v15", "stock"} else None)
        self.display("写入已校验，正在确认重启…")
        self.restart(result)
        return result, backup

    def write_firmware(self, device, path, backup_dir, expected_stock=None):
        self.run("firmware", path, "--device", device.path, "--backup-dir", backup_dir, "--yes")
        after = self.info(device.path)
        if (after.flash != device.flash or (device.unit and after.unit != device.unit)
                or (expected_stock is not None and after.stock != expected_stock)):
            raise ValueError("刷写后的设备或原厂版本与预期不符，请检查日志")
        return after

    def restore(self, file):
        self.start_log()
        metadata = self.verify_backup(file)
        device = self.read_device()
        original_unit = metadata.get("unit id")
        if original_unit and original_unit != device.unit:
            raise ValueError("备份的设备标识与当前 FM-1 不符")
        self.backup(device)
        self.display("正在恢复并校验备份。请保持供电和 USB 连接。")
        self.run("restore", file, "--device", device.path, "--backup-dir", file.parent, "--yes", "--keep-bootloader")
        restored = self.info(device.path)
        self.restart(restored)
        return restored
