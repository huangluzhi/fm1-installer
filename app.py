from __future__ import annotations

import io
import os
import queue
import sys
import threading
import time
import tkinter as tk
import webbrowser
from datetime import datetime
from dataclasses import replace
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from PIL import Image, ImageOps, ImageTk

from device import Flasher, NEW, RECOVERY, compatible, needs_stock
from sources import BY_KEY, ENTRIES, Release, Sources, get, hash_bytes, read_json, write_json


BUNDLE = Path(getattr(sys, "_MEIPASS", Path(__file__).parent))
ROOT = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "FM1 Installer"
FLASHER = BUNDLE / "backend" / "M-Flasher.exe"
REFRESH_WINDOW = 30 * 60
BG = "#0e1422"
PANEL = "#171f30"
SURFACE = "#202b40"
LINE = "#28364c"
FG = "#edf4ff"
MUTED = "#a7b5ca"
ACCENT = "#72e1b7"
FONT = ("Microsoft YaHei UI", 10)


class Installer:
    def __init__(self, window, data=ROOT, flasher=FLASHER):
        self.window = window
        self.root = data
        self.sources = Sources(data)
        self.flasher = flasher
        self.events = queue.Queue()
        self.device = None
        self.refreshing = False
        self.working = False
        self.previews = read_json(BUNDLE / "previews.json")
        self.release_data = {}
        saved = read_json(data / "releases.json")
        for item in saved if isinstance(saved, list) else ():
            try:
                release = Release(**item)
            except TypeError:
                continue
            if release.key in BY_KEY:
                self.release_data[release.id] = release
        self.installed = read_json(data / "installed.json")
        self.selected = ""
        self.image = None
        self.preview_path = None
        self.preview_workers = set()
        self.preview_errors = set()
        self.search = tk.StringVar()
        self.status = tk.StringVar(value="等待检查发布源")
        self.connected = tk.StringVar(value="设备尚未检测")
        self.build()
        self.update_table()
        window.after(70, self.drain)
        window.after(180, self.refresh)
        window.protocol("WM_DELETE_WINDOW", self.close)

    def build(self):
        w = self.window
        w.title("FM-1 固件安装器")
        w.geometry("1120x730")
        w.minsize(900, 635)
        w.configure(bg=BG)
        w.option_add("*Font", FONT)
        style = ttk.Style(w)
        style.theme_use("clam")
        style.configure("Treeview", font=FONT, background=PANEL, fieldbackground=PANEL, foreground=FG,
                        borderwidth=0, rowheight=31)
        style.configure("Treeview.Heading", background=SURFACE, foreground=FG, font=("Microsoft YaHei UI", 10, "bold"),
                        relief="flat", padding=(10, 7))
        style.map("Treeview", background=[("selected", "#284e52")], foreground=[("selected", FG)])
        style.configure("Vertical.TScrollbar", background=SURFACE, troughcolor=PANEL, bordercolor=PANEL)

        header = tk.Frame(w, bg=BG)
        header.pack(fill="x", padx=24, pady=(18, 15))
        tk.Label(header, text="FM-1 固件安装器", bg=BG, fg=FG,
                 font=("Microsoft YaHei UI", 21, "bold")).pack(side="left")
        self.refresh_button = self.button(header, "立即刷新", self.refresh)
        self.refresh_button.pack(side="right")
        self.device_button = self.button(header, "检测设备", self.probe)
        self.device_button.pack(side="right", padx=(0, 8))
        tk.Label(header, textvariable=self.connected, fg=MUTED, bg=BG).pack(side="right", padx=12)

        main = tk.Frame(w, bg=BG)
        main.pack(fill="both", expand=True, padx=24)
        main.columnconfigure(0, weight=1, minsize=430)
        main.columnconfigure(1, weight=0, minsize=390)
        main.rowconfigure(0, weight=1)
        listing = tk.Frame(main, bg=PANEL, padx=12, pady=12)
        listing.grid(row=0, column=0, sticky="nsew", padx=(0, 12))
        search = tk.Entry(listing, textvariable=self.search, bg=SURFACE, fg=FG, insertbackground=FG,
                          relief="flat", highlightthickness=1, highlightbackground=LINE, highlightcolor=ACCENT)
        tk.Label(listing, text="搜索固件", bg=PANEL, fg=MUTED).pack(anchor="w", pady=(0, 5))
        search.pack(fill="x", ipady=6, pady=(0, 12))
        self.search.trace_add("write", lambda *_: self.update_table())
        body = tk.Frame(listing, bg=PANEL)
        body.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(body, columns=("version", "state"), show="tree headings", selectmode="browse")
        self.tree.heading("#0", text="固件", anchor="w")
        self.tree.heading("version", text="发布版本", anchor="w")
        self.tree.heading("state", text="来源状态", anchor="w")
        self.tree.column("#0", width=180, minwidth=135, stretch=True)
        self.tree.column("version", width=110, minwidth=90, stretch=False)
        self.tree.column("state", width=106, minwidth=100, stretch=False)
        self.tree.pack(side="left", fill="both", expand=True)
        bar = ttk.Scrollbar(body, orient="vertical", command=self.tree.yview)
        bar.pack(side="right", fill="y")
        self.tree.configure(yscrollcommand=bar.set)
        self.tree.bind("<<TreeviewSelect>>", self.change)

        detail = tk.Frame(main, bg=PANEL, padx=16, pady=14)
        detail.grid(row=0, column=1, sticky="nsew")
        self.title = tk.Label(detail, fg=FG, bg=PANEL, anchor="w", font=("Microsoft YaHei UI", 17, "bold"))
        self.title.pack(fill="x")
        self.subtitle = tk.Label(detail, fg=MUTED, bg=PANEL, anchor="w")
        self.subtitle.pack(fill="x", pady=(2, 11))
        self.canvas = tk.Canvas(detail, width=352, height=239, bg=BG, highlightthickness=1,
                                highlightbackground=LINE, cursor="hand2")
        self.canvas.pack(fill="x")
        self.canvas.bind("<Button-1>", lambda _: self.large_preview())
        self.caption = tk.Label(detail, fg=MUTED, bg=PANEL, anchor="w", wraplength=350, justify="left")
        self.caption.pack(fill="x", pady=(5, 8))
        self.details = tk.Label(detail, fg=FG, bg=PANEL, anchor="nw", justify="left", wraplength=350)
        self.details.pack(fill="both", expand=True)
        self.install_button = self.button(detail, "安装最新版", self.install, primary=True)
        self.install_button.pack(fill="x", pady=(10, 7))
        self.author_button = self.button(detail, "用作者安装器 / 查看发布源", self.open_author)
        self.author_button.pack(fill="x")

        footer = tk.Frame(w, bg=BG)
        footer.pack(fill="x", padx=24, pady=(12, 16))
        tk.Label(footer, textvariable=self.status, fg=MUTED, bg=BG, anchor="w", justify="left",
                 wraplength=660).pack(side="left", fill="x", expand=True)
        self.restore_button = self.button(footer, "恢复备份", self.restore)
        self.restore_button.pack(side="right")
        self.files_button = self.button(footer, "备份与日志", self.open_folder)
        self.files_button.pack(side="right", padx=7)

    @staticmethod
    def button(parent, text, action, primary=False):
        return tk.Button(parent, text=text, command=action, font=FONT, relief="flat", bd=0, cursor="hand2",
                         bg=ACCENT if primary else SURFACE, fg=BG if primary else FG, padx=12, pady=7,
                         activebackground="#a1f0d3" if primary else LINE,
                         activeforeground=BG if primary else FG, disabledforeground="#67788f")

    def close(self):
        if self.working:
            messagebox.showinfo("设备操作进行中", "请等待刷写工具完成当前操作。", parent=self.window)
        else:
            self.window.destroy()

    def drain(self):
        for _ in range(80):
            try:
                callback, args = self.events.get_nowait()
            except queue.Empty:
                break
            callback(*args)
        self.window.after(70, self.drain)

    def post(self, callback, *args):
        self.events.put((callback, args))

    def refresh(self):
        if self.refreshing or self.working:
            return
        self.refreshing = True
        self.refresh_button.configure(state="disabled")
        self.status.set(f"正在自动检查 {len(ENTRIES)} 项发布源…")
        snapshot = dict(self.release_data)

        def refresh_all():
            try:
                self.sources.refresh(snapshot, lambda key, items: self.post(self.apply_release, key, items))
            except Exception as error:
                self.post(self.finish_refresh, str(error))
                return
            self.post(self.finish_refresh, "")

        threading.Thread(target=refresh_all, daemon=True).start()

    def apply_release(self, key, items):
        self.release_data = {rid: release for rid, release in self.release_data.items() if release.key != key}
        self.release_data.update((release.id, release) for release in items)
        self.update_table()

    def finish_refresh(self, error):
        self.refreshing = False
        self.update_controls()
        updates = {r.key for r in self.release_data.values() if r.checked and not r.error}
        if not self.working:
            self.status.set(error or f"已确认 {len(updates)}/{len(ENTRIES)} 项发布源。不可用的来源可从详情打开。")

    def entries(self):
        for entry in ENTRIES:
            found = [release for release in self.release_data.values() if release.key == entry.key]
            yield from found or (Release(entry.key, "", entry.origin),)

    def update_table(self):
        query = self.search.get().strip().casefold()
        wanted = []
        selected = self.selected
        for r in self.entries():
            name = BY_KEY[r.key].name + (" · " + r.variant if r.variant else "")
            if query and query not in name.casefold():
                continue
            state = ("上次确认" if r.checked else "检查失败") if r.error else ("已查源" if r.checked else "待检查")
            if self.device and r.checked and not compatible(r, self.device.flash):
                state = "不兼容 / 未核实"
            if self.tree.exists(r.id):
                self.tree.item(r.id, text="  " + name, values=(r.version or "—", state))
            else:
                self.tree.insert("", "end", iid=r.id, text="  " + name, values=(r.version or "—", state))
            wanted.append(r.id)
        for child in self.tree.get_children():
            if child not in wanted:
                self.tree.delete(child)
        for index, identifier in enumerate(wanted):
            self.tree.move(identifier, "", index)
        if wanted:
            if selected not in wanted:
                selected = next((identifier for identifier in wanted if identifier.startswith(selected + ":")), wanted[0])
            if self.tree.selection() != (selected,):
                self.tree.selection_set(selected)
            self.selected = selected
        else:
            self.selected = ""
        self.show_detail()

    def change(self, _):
        selection = self.tree.selection()
        if selection and selection[0] != self.selected:
            self.selected = selection[0]
            self.show_detail()

    def current(self):
        key = self.selected.split(":")[0]
        if key in BY_KEY:
            return self.release_data.get(self.selected) or Release(key, "", BY_KEY[key].origin)
        return None

    def show_detail(self):
        r = self.current()
        self.title.configure(text=BY_KEY[r.key].name + (" · " + r.variant if r.variant else "") if r else "选择固件")
        when = datetime.fromtimestamp(r.checked).strftime("%Y-%m-%d %H:%M") if r and r.checked else "尚未确认"
        subtitle = f"{r.version or '版本待检查'}  ·  {when}" if r else ""
        self.subtitle.configure(text=subtitle)
        lines = []
        if r:
            source = BY_KEY[r.key].repo or r.page.split("/")[2]
            chip = {"both": "新旧闪存", "old": "仅旧闪存", "new-only": "仅新闪存"}.get(r.chip, "新闪存尚未确认")
            lines.extend((f"发布源  {source}", f"兼容性  {chip}"))
            current = "未知"
            if self.device:
                record = self.installed.get(self.device.unit, {})
                if r.key in ("stock", "v15") and self.device.stock:
                    current = f"原厂 V{self.device.stock}"
                    if r.version == f"V{self.device.stock}":
                        current += " · 已安装该版本"
                    elif r.key == "stock" and r.version.startswith("V") and r.version[1:].isdigit():
                        if int(r.version[1:]) > self.device.stock:
                            current += " · 可更新"
                elif self.device.unit and record.get("id") == r.id and record.get("readback") == self.device.firmware:
                    previous = "上次由本程序安装  " + record.get("version", "未知")
                    if r.sha and record.get("sha") != r.sha and r.checked and not r.error:
                        previous += " · 有新发布"
                    lines.append(previous)
                elif self.device.stock:
                    current = f"原厂 V{self.device.stock}"
                if r.checked and not compatible(r, self.device.flash):
                    lines.append("当前闪存没有此版本的兼容记录")
                elif needs_stock(r, self.device):
                    lines.append("安装时先写入原厂 V15，再安装所选固件")
            lines.append("本机版本  " + current)
            if r.error:
                lines.append("来源检查失败  " + r.error[:140])
            elif r.asset and not r.sha:
                lines.append("发布包缺少可用校验值")
        self.details.configure(text="\n".join(lines))
        self.show_preview(r.key if r else "")
        self.update_controls()

    def show_preview(self, key):
        self.canvas.delete("all")
        self.image = None
        self.preview_path = None
        source = self.previews.get(key)
        if not source:
            self.caption.configure(text="")
            self.canvas.create_text(176, 119, text="暂无可用的固件截图", fill=MUTED, font=FONT)
            return
        url = source["url"]
        packaged = BUNDLE / "previews" / (key + ".png")
        path = packaged if packaged.is_file() else self.root / "previews" / (hash_bytes(url.encode())[:24] + ".png")
        self.caption.configure(text=source["label"] + "  ·  点击放大")
        if path.exists():
            try:
                with Image.open(path) as original:
                    image = ImageOps.contain(original, (340, 227), Image.Resampling.LANCZOS)
                    self.image = ImageTk.PhotoImage(image)
                self.canvas.create_image(176, 119, image=self.image)
                self.preview_path = path
                return
            except (OSError, ValueError):
                pass
        if key in self.preview_errors:
            self.canvas.create_text(176, 119, text="截图暂时无法加载", fill=MUTED, font=FONT)
            self.caption.configure(text="可从发布源查看截图")
            return
        self.canvas.create_text(176, 119, text="正在加载预览…", fill=MUTED, font=FONT)
        if key in self.preview_workers:
            return
        self.preview_workers.add(key)

        def load():
            try:
                raw = get(url, 5 * 1024 * 1024)
                with Image.open(io.BytesIO(raw)) as image:
                    if image.width * image.height > 10_000_000:
                        raise ValueError("图片尺寸过大")
                    image.thumbnail((1400, 1000))
                    path.parent.mkdir(parents=True, exist_ok=True)
                    image.convert("RGB").save(path, "PNG")
            except Exception:
                self.post(self.preview_loaded, key, False)
                return
            self.post(self.preview_loaded, key, True)

        threading.Thread(target=load, daemon=True).start()

    def preview_loaded(self, key, ok):
        self.preview_workers.discard(key)
        if not ok:
            self.preview_errors.add(key)
        if self.current() and self.current().key == key:
            if ok:
                self.show_preview(key)
            else:
                self.canvas.delete("all")
                self.canvas.create_text(176, 119, text="截图暂时无法加载", fill=MUTED, font=FONT)
                self.caption.configure(text="可从发布源查看截图")

    def large_preview(self):
        if not self.preview_path:
            return
        top = tk.Toplevel(self.window)
        top.configure(bg=BG)
        top.title(BY_KEY[self.current().key].name + " · 预览")
        with Image.open(self.preview_path) as original:
            screen = (min(1050, top.winfo_screenwidth() - 90), min(760, top.winfo_screenheight() - 110))
            image = original.resize((original.width * 2, original.height * 2), Image.Resampling.NEAREST) if original.width <= 300 else original
            top.preview_image = ImageTk.PhotoImage(ImageOps.contain(image, screen, Image.Resampling.LANCZOS))
        tk.Label(top, image=top.preview_image, bg=BG, padx=10, pady=10).pack()

    def update_controls(self):
        r = self.current()
        installed = bool(r and r.asset and r.sha and r.checked and not r.error)
        enabled = installed and not self.working and (not self.device or compatible(r, self.device.flash))
        self.install_button.configure(state="normal" if enabled else "disabled",
                                      text="恢复原厂 V15" if r and r.key == "v15" else "安装最新版")
        self.author_button.configure(state="normal" if r and not self.working else "disabled")
        self.device_button.configure(state="disabled" if self.working else "normal")
        self.restore_button.configure(state="disabled" if self.working else "normal")
        self.refresh_button.configure(state="disabled" if self.working or self.refreshing else "normal")

    def open_author(self):
        r = self.current()
        if r:
            entry = BY_KEY[r.key]
            webbrowser.open(entry.page or r.page)

    def open_folder(self):
        self.root.mkdir(parents=True, exist_ok=True)
        os.startfile(self.root)

    def launch(self, job, complete):
        self.working = True
        self.update_controls()
        flasher = Flasher(self.flasher, self.root, lambda line: self.post(self.status.set, line))

        def worker():
            try:
                result = job(flasher)
            except Exception as error:
                note = str(error)
                if flasher.log_path:
                    note += "\n\n日志  " + str(flasher.log_path)
                self.post(self.done, None, None, note)
                return
            self.post(self.done, complete, result, "")

        threading.Thread(target=worker, daemon=True).start()

    def done(self, complete, result, error):
        self.working = False
        if error:
            self.device = None
            self.connected.set("设备状态待检测")
            self.status.set(error.splitlines()[0])
            self.update_table()
            if messagebox.askyesno("操作未完成", error + "\n\n打开 FM-1 恢复指南？", parent=self.window):
                webbrowser.open(RECOVERY)
        else:
            complete(result)
        self.update_controls()

    def known_device(self, device):
        self.device = device
        self.connected.set("FM-1  ·  " + ("新闪存" if device.flash == NEW else "旧闪存"))
        self.update_table()

    def probe(self):
        self.status.set("正在检查设备和闪存…")

        def read(flasher):
            flasher.start_log()
            return flasher.probe()

        def complete(device):
            self.known_device(device)
            self.status.set(f"已识别 {device.model}，闪存 {device.flash}")

        self.launch(read, complete)

    def install(self):
        r = self.current()
        if not r or self.working:
            return
        if time.time() - r.checked > REFRESH_WINDOW and self.refreshing:
            self.status.set("当前结果已超过 30 分钟，正在重新检查")
            return
        self.status.set("准备安装。请保持 FM-1 供电和 USB 连接。")

        def job(flasher):
            release = r
            if time.time() - release.checked > REFRESH_WINDOW:
                flasher.display("正在重新检查所选固件的发布版本…")
                rows = self.sources.hub()
                entry = BY_KEY[release.key]
                latest = self.sources.check(entry, rows.get(entry.slug, {}))
                release = next((item for item in latest if item.id == r.id), None)
                if not release:
                    raise ValueError("发布源已变更，未发现所选版本")
                release = replace(release, checked=time.time())
                self.post(self.apply_release, release.key,
                          [release if item.id == release.id else replace(item, checked=release.checked)
                           for item in latest])
                if release.sha != r.sha or release.version != r.version:
                    raise ValueError("发现了新的发布包。请查看更新后的版本，再点击安装。")
            return release, flasher.install(release, self.sources)

        def complete(result):
            release, (device, backup) = result
            if device.unit:
                self.installed[device.unit] = {"id": release.id, "version": release.version,
                                               "sha": release.sha, "readback": device.firmware}
                write_json(self.root / "installed.json", self.installed)
            self.known_device(device)
            self.status.set("刷写已校验，FM-1 已重启。完整备份：" + str(backup.name))

        self.launch(job, complete)

    def restore(self):
        selected = filedialog.askopenfilename(parent=self.window, title="选择此 FM-1 的完整闪存备份",
                                              initialdir=self.root / "backups", filetypes=[("完整备份", "*.bin")])
        if not selected or not messagebox.askokcancel("恢复备份", "将用此完整备份恢复固件、工程和设置。继续？", parent=self.window):
            return
        self.status.set("正在准备恢复备份…")

        def complete(device):
            self.installed.pop(device.unit, None)
            write_json(self.root / "installed.json", self.installed)
            self.known_device(device)
            self.status.set("恢复已校验，FM-1 已重启。")

        self.launch(lambda flasher: flasher.restore(Path(selected)), complete)


if __name__ == "__main__":
    window = tk.Tk()
    if sys.platform == "win32":
        import ctypes
        create_mutex = ctypes.WinDLL("kernel32", use_last_error=True).CreateMutexW
        create_mutex.argtypes = (ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p)
        create_mutex.restype = ctypes.c_void_p
        mutex = create_mutex(None, False, "Local\\FM1Installer")
        if mutex and ctypes.get_last_error() == 183:
            window.withdraw()
            messagebox.showinfo("FM-1 固件安装器", "安装器已在运行。", parent=window)
            window.destroy()
            raise SystemExit
    Installer(window)
    window.mainloop()
