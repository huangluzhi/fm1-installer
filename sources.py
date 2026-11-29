from __future__ import annotations

import base64
import hashlib
import html
import io
import json
import re
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from urllib.parse import urljoin, urlsplit
from urllib.request import Request, urlopen


HUB = "https://thefirmwarehub.com/"
STOCK = "https://www.m-vave.com/download"
OPEN = "https://open.m-vave.com/fm1-workbench"
V15_URL = (
    "https://raw.githubusercontent.com/m-vave/fm1_open/"
    "b178ac43c25f010c60a878056fb5331fe693fd62/sdk/firmware/FM-1_015.fwsc"
)
V15_HASH = "db1642b2b6fa5c2cccb11ffd13878068bb28601678d3644049f99dc40e7edb8a"
MAX_PACKAGE = 8 * 1024 * 1024
USER_AGENT = "FM1-Installer/1.0 (Windows release checker)"


@dataclass(frozen=True)
class Entry:
    key: str
    name: str
    repo: str = ""
    slug: str = ""
    asset: str = ""
    page: str = ""

    @property
    def origin(self):
        return self.page or "https://github.com/" + self.repo


ENTRIES = (
    Entry("stock", "原厂最新版", page=STOCK),
    Entry("v15", "原厂 V15（回刷）", page=OPEN),
    Entry("open", "FM1 Open", page=OPEN),
    Entry("sloop", "SLOOP", "isod89/sloop-fm1", "sloop", r"sloop-[0-9].*"),
    Entry("felucca", "Felucca", "hugelton/Felucca", "felucca", r"felucca-[0-9].*"),
    Entry("jiant", "JIANT FM", "juanjiant-bit/JIANT", "jiant", page="https://juanjiant-bit.github.io/JIANT/webapp/installer/"),
    Entry("x0x", "X0X", "charlesvestal/fm1-x0x", "x0x", r"x0x-[0-9].*"),
    Entry("melodee", "Melodee", "keremimo/melodee", "melodee", r"melodee-?v?[0-9].*"),
    Entry("skiff", "Skiff", "illuminus5/skiff", "skiff", r"skiff-[0-9].*"),
    Entry("amb", "AMB-1", "charlesvestal/fm1-amb", "amb", r"amb-?[0-9].*"),
    Entry("choralroot", "ChoralRoot", "Quixotic7/ChoralRootFM1", "choralroot", r"choralroot-[0-9]+(?:\.[0-9]+)+"),
    Entry("loom", "LOOM-8", "charlesvestal/fm1-loom", "loom", r"loom-[0-9].*"),
    Entry("ghoulbox", "GHOULBOX", "jasonpersinger/ghoulbox-fm1-dungeon-synth", "ghoulbox", r"ghoulbox[-_].*"),
    Entry("clipper", "Clipper", "isod89/clipper-fm1", "clipper", r"clipper-[0-9].*"),
    Entry("fomni", "FoMni-1", "charlesvestal/fm1-fomni", "fomni", r"(?:fomni|omni)-[0-9].*"),
    Entry("fmlab", "FM Lab", "jsmith13/fm_lab", "", r"fmlab-\d+\.\d+\.\d+(?:-[a-z0-9.-]+)?"),
    Entry("obervave", "OberVave", "zvenson/obervave", "obervave", r"obervave-[0-9].*"),
    Entry("hortator", "Hortator", "deadactive/hortator", "hortator", r"hortator(?!.+(?:ble|bluetooth)).*"),
    Entry("shrub", "SHRUB", page="https://shrub.audio/editor/install"),
    Entry("baud", "Baud Girl FM-1+VA", page="https://baudgirl.com/work/FM-1%2BVA/install"),
    Entry("fm1dock", "fm1-dock", "joakimeriksson/fm1-dock", "fm1dock", r"fm1-dock-(?:standard-)?v?[0-9]+(?:\.[0-9]+)+(?:-standard)?"),
    Entry("sloopdx", "sloopDX", "zvenson/dxsloop", "sloopdx", r"(?:sloopdx|felucca)-[0-9].*"),
    Entry("zp12", "zp12", "zvenson/zp12", "zp12", r"zp12-[0-9].*", "https://zp12.designburgapps.com/install/"),
    Entry("april", "April OS", page="https://beashoko.github.io/april-os/"),
    Entry("dub", "DUB-1", "sbegueria/fm1-dub", "dub", r"(?:fm1-)?dub(?:-1)?-v?[0-9].*"),
    Entry("hyp1", "HYP-1", "RustyPawz/fm1-HYP1", "hyp1", page="https://rustypawz.github.io/fm1-HYP1/install/"),
    Entry("opdream", "OP dream", "bertrandhustle2/skiff", "opdream", r"opdream-[0-9].*"),
    Entry("orbit", "ORBIT", "dspaudio/orbit", "orbit"),
    Entry("viscera", "VISCERA:TAPE", "De-Pattern/viscera", "", r"viscera-v?2\.[0-9].*|viscera-v?[3-9][0-9]*\.[0-9].*", "https://de-pattern.github.io/viscera/"),
)
BY_KEY = {entry.key: entry for entry in ENTRIES}


@dataclass(frozen=True)
class Release:
    key: str
    version: str
    page: str
    asset: str = ""
    sha: str = ""
    chip: str = ""
    product: str = ""
    variant: str = ""
    checked: float = 0
    error: str = ""

    @property
    def id(self):
        return self.key + (":" + self.variant if self.variant else "")


def get(url, limit=MAX_PACKAGE):
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname or parts.username or parts.password:
        raise ValueError("发布地址必须使用 HTTPS")
    request = Request(url, headers={"User-Agent": USER_AGENT, "Accept": "*/*"})
    with urlopen(request, timeout=16) as response:
        if urlsplit(response.url).scheme != "https":
            raise ValueError("发布源重定向到了非 HTTPS 地址")
        content = response.read(limit + 1)
    if len(content) > limit:
        raise ValueError("发布文件超过允许大小")
    return content


def read_json(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    temp.replace(path)


def hash_bytes(data):
    return hashlib.sha256(data).hexdigest()


def decode_product(data):
    if len(data) < 960:
        raise ValueError("刷机包过短")
    product = "".join(chr((value - i - 1) & 255) for i, value in enumerate(data[47:960:48]) if value != 125)
    if not re.fullmatch(r"(?:FM-1_[0-9]{3,10}|FM1_(?:OFFICIAL_OPEN|COMMUNITY_\d+))", product):
        raise ValueError("刷机包里的设备标识不是 M-VAVE FM-1")
    return product


def unpack_package(data):
    if not data.startswith(b"PK\x03\x04"):
        return data
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        matches = [item for item in archive.infolist() if item.filename.lower().endswith(".fwsc")]
        if len(matches) != 1 or matches[0].file_size > MAX_PACKAGE:
            raise ValueError("发布压缩包没有唯一的 FM-1 刷机文件")
        return archive.read(matches[0])


def obj(source, name):
    match = re.search(r"\b(?:const|let|var)\s+" + name + r"\s*=\s*(?=\{)", source)
    if not match:
        raise ValueError("作者安装页没有公开固件描述")
    return json.JSONDecoder().raw_decode(source[match.end():])[0]


def capture(pattern, source):
    match = re.search(pattern, source, re.I | re.S)
    if not match:
        raise ValueError("作者页面的固件字段尚未找到")
    return html.unescape(match[1])


def same_origin(base, path):
    url = urljoin(base, path)
    if urlsplit(url).netloc != urlsplit(base).netloc:
        raise ValueError("固件描述使用了意外的下载域名")
    return url


def v15_release():
    return Release("v15", "V15", OPEN, V15_URL, V15_HASH, "both", "FM-1_015", checked=time.time())


class Sources:
    def __init__(self, root):
        self.root = root

    def hub(self):
        path = self.root / "hub.json"
        stored = read_json(path)
        if time.time() - stored.get("attempted", 0) >= 86400:
            stored["attempted"] = time.time()
            try:
                stored["rows"] = json.loads(get(HUB + "catalog.json"))["firmwares"]
            except (OSError, ValueError, KeyError):
                pass
            write_json(path, stored)
        return {row["id"]: row for row in stored.get("rows", [])}

    def obtain(self, release):
        if not release.asset or not release.sha:
            raise ValueError("该版本需要作者安装器或缺少可校验的下载包")
        if not re.fullmatch(r"[0-9a-f]{64}", release.sha):
            raise ValueError("无效的包校验值")
        path = self.root / "packages" / (release.sha + ".fwsc")
        if path.exists():
            data = path.read_bytes()
            if hash_bytes(data) == release.sha:
                self.verify_product(release, data)
                return path
        if release.asset == "embedded":
            current = self.publisher(BY_KEY[release.key], {})
            if current.sha != release.sha:
                raise ValueError("嵌入的刷机包已更新，请先刷新发布源")
            self.verify_product(release, path.read_bytes())
            return path
        data = unpack_package(get(release.asset))
        if hash_bytes(data) != release.sha:
            raise ValueError("下载的 SHA-256 与发布版本不符")
        self.verify_product(release, data)
        return self.stash(data)

    @staticmethod
    def verify_product(release, data):
        product = decode_product(data)
        if release.product and release.product != product:
            raise ValueError("刷机包标识与发布源记录不一致")

    def stash(self, data):
        digest = hash_bytes(data)
        directory = self.root / "packages"
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / (digest + ".fwsc")
        if not path.exists() or hash_bytes(path.read_bytes()) != digest:
            import tempfile
            with tempfile.NamedTemporaryFile(dir=directory, delete=False) as tmp:
                tmp.write(data)
            Path(tmp.name).replace(path)
        return path

    def public_package(self, release, data=None):
        if data is None:
            data = get(release.asset)
        raw_digest = hash_bytes(data)
        data = unpack_package(data)
        digest = hash_bytes(data)
        if release.sha and release.sha not in (raw_digest, digest):
            raise ValueError("作者发布的包校验失败")
        self.verify_product(release, data)
        self.stash(data)
        return replace(release, sha=digest, product=decode_product(data))

    def publisher(self, entry, row):
        page = get(entry.origin).decode("utf-8-sig", errors="replace")
        if entry.key == "stock":
            # This section is the download centre's FM-1 listing, not a pedal
            # manual or the similarly named SMK-37 firmware further down.
            version = capture(r">\s*FM-1\s*</h[1-6]>\s*<p>.*?Version(?:\s|</span>)*(V\d+)", page)
            target = capture(r"""href=["']([^"']*/software/firmware/FM-1\.(?:fwsc|zip)(?:\?[^"']*)?)["']""", page)
            return self.public_package(Release(entry.key, version, entry.origin, target, chip="both", product=f"FM-1_{int(version[1:]):03}"))
        if entry.key == "open":
            decoded = None
            for script in re.findall(r'<script\b[^>]*\bsrc="(/assets/fm1/[^"]+\.js)"', page):
                code = get(same_origin(entry.origin, script)).decode("utf-8-sig")
                if re.search(r"\bconst FM1_PACKAGE\s*=\s*\{", code):
                    decoded = obj(code, "FM1_PACKAGE")
                    break
            if not decoded:
                raise ValueError("官方工作台的固件描述未找到")
            url = same_origin(entry.origin, decoded["url"])
            return self.public_package(Release(entry.key, decoded["release_version"], entry.origin, url, decoded["sha256"], "both", decoded["product"]))
        if entry.key == "baud":
            version = capture(r'data-version="FM-1_(\d+)"', page)
            path = capture(r'data-file="([^"]+\.fwsc)"', page)
            sha = capture(r'data-sha256="([0-9a-f]{64})"', page)
            return self.public_package(Release(entry.key, version, entry.origin, same_origin(entry.origin, path), sha))
        if entry.key == "shrub":
            path = capture(r'id="download-hosted"[^>]+href="([^"]+\.fwsc)"', page)
            url = same_origin(entry.origin, path)
            data = get(url)
            # The public installer reuses a URL and package identity across builds.
            # Track the binary independently of the published guide's label.
            version = "Beta"
            try:
                guide = get("https://shrub.audio/guide/").decode("utf-8")
                version = capture(r"Firmware\s+(V[0-9.]+)", guide) + " Beta"
            except (OSError, ValueError):
                pass
            return self.public_package(Release(entry.key, version, entry.origin, url), data)
        if entry.key == "april":
            version = capture(r'AprilOSBETA([0-9.]+)\.fwsc', page)
            encoded = capture(r'const\s+DEFAULT_FIRMWARE\s*=\s*"([A-Za-z0-9+/=\s]+)"', page)
            data = base64.b64decode(re.sub(r"\s", "", encoded), validate=True)
            return self.public_package(Release(entry.key, version + " Beta", entry.origin, "embedded"), data)
        if entry.key in {"jiant", "hyp1", "zp12"}:
            meta = obj(page, "meta")
            release = Release(entry.key, meta["version"], entry.origin, same_origin(entry.origin, meta["pkg"]), product=meta["product"])
            return self.public_package(self.with_hub(release, row))
        raise ValueError("作者需要通过自己的安装页提供刷机包")

    @staticmethod
    def with_hub(release, row):
        normalize = lambda value: value.casefold().removeprefix("v")
        if not row or normalize(str(row.get("version", ""))) != normalize(release.version):
            return release
        hub_sha = str(row.get("sha256", ""))
        if not re.fullmatch(r"[0-9a-f]{64}", hub_sha):
            return release
        if release.sha and hub_sha != release.sha:
            return release
        if release.product and row.get("product") != release.product:
            return release
        return replace(release, sha=hub_sha, chip="both" if row.get("chip") == "new" else row.get("chip", ""),
                       product=row.get("product") or release.product)

    def github(self, entry, row):
        releases = json.loads(get(f"https://api.github.com/repos/{entry.repo}/releases?per_page=20"))
        variants = (("普通版", r"orbit"), ("蓝牙版", r"orbit-ble")) if entry.key == "orbit" else (("", entry.asset),)
        all_found = []
        for variant, expression in variants:
            found = []
            for info in sorted(releases, key=lambda item: item.get("published_at") or "", reverse=True):
                if info.get("draft"):
                    continue
                assets = [asset for asset in info["assets"]
                          if re.fullmatch(rf"(?:{expression})\.fwsc", asset["name"], re.I)
                          and not re.search(r"smk|elite|mke|starry", asset["name"], re.I)]
                if len(assets) == 1:
                    found.append((info, assets[0]))
            choices = [(variant, *option) for option in found[:1]]
            if not variant and found and found[0][0].get("prerelease"):
                stable = next((record for record in found if not record[0].get("prerelease")), None)
                if stable:
                    choices = [("正式版", *stable), ("测试版", *found[0])]
            for label, info, asset in choices:
                title = str(info["tag_name"]).removeprefix("v")
                explicit = str(row.get("tag")) == info["tag_name"]
                version = str(row["version"]) if explicit else re.sub(r"^[a-z][\w-]*-v?(?=\d)", "", title, flags=re.I)
                url = asset["browser_download_url"]
                if not url.lower().startswith(f"https://github.com/{entry.repo}/releases/download/".lower()):
                    raise ValueError("GitHub 资源链接不属于已登记的作者仓库")
                digest = (asset.get("digest") or "").removeprefix("sha256:")
                release = Release(entry.key, version, info["html_url"], url, digest, variant=label)
                if entry.key == "orbit" and version in {"1.0.0", "1.0.1B"}:
                    release = replace(release, chip="old")
                release = self.with_hub(release, row)
                if not release.sha:
                    release = self.public_package(release)
                all_found.append(release)
        if not all_found:
            raise ValueError("作者 GitHub 发布中没有能唯一匹配的 FM-1 刷机包")
        return all_found

    def check(self, entry, row):
        if entry.key == "v15":
            release = v15_release()
            self.obtain(release)
            return [release]
        if entry.key in {"stock", "open", "baud", "shrub", "april", "jiant", "zp12", "hyp1"}:
            try:
                return [self.publisher(entry, row)]
            except (OSError, ValueError, KeyError):
                if not entry.asset:
                    raise
        return self.github(entry, row)

    def refresh(self, previous, on_result, only=None):
        rows = self.hub()
        results = dict(previous)
        with ThreadPoolExecutor(max_workers=5) as executor:
            pending = {executor.submit(self.check, entry, rows.get(entry.slug, {})): entry
                       for entry in ENTRIES if only is None or entry.key == only}
            for task in as_completed(pending):
                entry = pending[task]
                try:
                    releases = [replace(item, checked=time.time(), error="") for item in task.result()]
                except (OSError, ValueError, KeyError, TypeError) as error:
                    old = [item for item in previous.values() if item.key == entry.key]
                    releases = [replace(item, error=str(error)) for item in old] or [
                        Release(entry.key, "", entry.origin, error=str(error))
                    ]
                for key in [key for key, item in results.items() if item.key == entry.key]:
                    results.pop(key)
                results.update((item.id, item) for item in releases)
                on_result(entry.key, releases)
        write_json(self.root / "releases.json", [asdict(item) for item in results.values()])
        return results
