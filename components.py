"""Desktop component catalog, verified downloads and local installation jobs."""
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import zipfile

import httpx
import agents
import dictation
import network
import paths

BASE = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).parent
OFFLINE = BASE / "offline"
CACHE = paths.DATA / "components"
TS = "https://pkgs.tailscale.com/stable/"
PROJECT = "fuhao-sz/agent-pocket"
NTFY = "binwiederhier/ntfy-android"
MODEL = json.loads((Path(__file__).parent/"web/model.json").read_text("utf8"))
WINGET = {"codex":"OpenAI.Codex", "claude":"Anthropic.ClaudeCode"}
SYSTEM = Path(os.getenv("SystemRoot", "C:/Windows"))/"System32"
LIMIT = 400 * 1024 * 1024


@dataclass(frozen=True)
class Package:
    version: str
    url: str
    sha: str

    @property
    def filename(self):
        return self.url.rsplit("/", 1)[1]


def version(s):
    if not re.fullmatch(r"\d{1,4}(?:\.\d{1,4}){2}", s):
        raise ValueError("version")
    return tuple(map(int, s.split(".")))


def checksum(s):
    if not re.fullmatch("[0-9a-f]{64}", s):
        raise ValueError("checksum")
    return s


def speech_model(info):
    date = info["version"]
    if not re.fullmatch(r"20\d\d-\d\d-\d\d", date):
        raise ValueError("model date")
    name = f"sherpa-onnx-paraformer-zh-small-{date}.tar.bz2"
    return Package(date, "https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/"+name,
                   checksum(info["sha256"]))


def ntfy(version_string, sha):
    version(version_string)
    return Package(version_string, f"https://github.com/{NTFY}/releases/download/v{version_string}/ntfy-{version_string}-fdroid-release.apk", checksum(sha))


BUNDLED = {
    "tailscale": Package("1.106.6", TS+"tailscale-setup-1.106.6-amd64.msi",
                         "9b7bef47bc3b6eb717118fc591413321eb0737c59b801c5347ec71dd25cab38b"),
    "android": Package("1.106.6", TS+"tailscale-android-universal-1.106.6.apk",
                       "698caf1923a2daf517f4ac249e7fcac48c052921b94a0b5ac906ea07d09e5d08"),
    "ntfy": ntfy("1.25.2", "8a1075c0963caa1e0dc404996531bc641cb2b982f92a4bc692d4999f9eb53f39"),
    "speech": speech_model(MODEL),
}
MOBILE = {"android":"https://pkgs.tailscale.com/stable/#android",
          "ios":"https://tailscale.com/download/ios",
          "ntfy":f"https://github.com/{NTFY}/releases/latest"}


def read_url(url):
    r = httpx.get(url, timeout=9, headers={"User-Agent":"AgentPocket/"+paths.VERSION})
    r.raise_for_status()
    return r.text.strip()


def latest(key):
    if key == "speech":
        item = speech_model(json.loads(read_url(f"https://raw.githubusercontent.com/{PROJECT}/main/web/model.json")))
        if item.version < MODEL["version"]:
            raise ValueError("old manifest")
        return item
    if key in ("tailscale", "android"):
        data = json.loads(read_url(TS+"?mode=json"))
        v = data["MSIsVersion" if key=="tailscale" else "APKsVersion"]
        if version(v) < version(BUNDLED[key].version):
            raise ValueError("old manifest")
        name = f"tailscale-setup-{v}-amd64.msi" if key=="tailscale" else f"tailscale-android-universal-{v}.apk"
        return Package(v, TS+name, checksum(read_url(TS+name+".sha256").lower()))
    repo = NTFY if key=="ntfy" else PROJECT
    data = json.loads(read_url(f"https://api.github.com/repos/{repo}/releases/latest"))
    v = data["tag_name"].removeprefix("v")
    version(v)
    if key=="app":
        return Package(v, f"https://github.com/{PROJECT}/releases/tag/v{v}", "")
    if version(v) < version(BUNDLED["ntfy"].version):
        raise ValueError("old manifest")
    asset = next(a for a in data["assets"] if a["name"]==f"ntfy-{v}-fdroid-release.apk")
    return ntfy(v, asset["digest"].removeprefix("sha256:"))


def file_hash(file):
    with file.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def cached(item):
    for root in (CACHE, OFFLINE):
        file = root/item.filename
        if file.is_file() and file_hash(file)==item.sha:
            return file


def download(item, report):
    existing = cached(item)
    if existing:
        return existing
    CACHE.mkdir(parents=True, exist_ok=True)
    for attempt in range(3):
        try:
            with tempfile.TemporaryDirectory(dir=CACHE) as temp:
                part = Path(temp)/item.filename
                with httpx.stream("GET", item.url, follow_redirects=True, timeout=35) as response:
                    response.raise_for_status()
                    if response.url.scheme != "https":
                        raise ValueError("redirect")
                    total = int(response.headers.get("Content-Length") or 0)
                    with part.open("wb") as out:
                        for chunk in response.iter_bytes(256*1024):
                            if out.tell()+len(chunk)>LIMIT:
                                raise ValueError("size")
                            out.write(chunk)
                            report(phase="download", received=out.tell(), total=total, attempt=attempt+1)
                report(phase="verify")
                if file_hash(part)!=item.sha:
                    raise ValueError("checksum")
                return part.replace(CACHE/item.filename)
        except (ValueError, httpx.HTTPError):
            if attempt==2:
                raise
            report(phase="retry", attempt=attempt+2)
            time.sleep(2**attempt)


def verify_msi(file):
    command = """$sig=Get-AuthenticodeSignature -LiteralPath $env:POCKET_MSI
if ($sig.Status -ne 'Valid' -or $sig.SignerCertificate.Subject -notmatch '^CN=Tailscale Inc\\.,') {exit 1}"""
    subprocess.run([str(SYSTEM/"WindowsPowerShell/v1.0/powershell.exe"), "-NoProfile",
                    "-NonInteractive", "-Command", command], env=dict(os.environ, POCKET_MSI=str(file)),
                   check=True, capture_output=True, creationflags=agents.HIDDEN, timeout=90)


def install_model(file, item):
    if os.getenv("POCKET_SPEECH"):
        raise ValueError("custom model")
    root = paths.DATA/"models"
    root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        staging = Path(tmp)
        prefix = item.filename.removesuffix(".tar.bz2")+"/"
        with tarfile.open(file, "r|bz2") as archive:
            for entry in archive:
                name = entry.name.removeprefix(prefix)
                if entry.name!=prefix+name or name not in ("tokens.txt","model.int8.onnx"):
                    continue
                if not entry.isfile() or not 0<entry.size<LIMIT:
                    raise ValueError("archive")
                with archive.extractfile(entry) as src, (staging/name).open("xb") as dst:
                    shutil.copyfileobj(src, dst)
                if all((staging/n).exists() for n in ("model.int8.onnx","tokens.txt")):
                    break
        dictation.activate(staging, item.version)


def installed_tailscale():
    try:
        return network.tailscale()
    except ValueError:
        return None


def tailscale_version():
    exe = installed_tailscale()
    if exe:
        try:
            result = subprocess.run([exe, "version"], capture_output=True, timeout=5, creationflags=agents.HIDDEN)
            return re.match(rb"\d+\.\d+\.\d+", result.stdout).group().decode()
        except (OSError, subprocess.SubprocessError, AttributeError):
            pass
    return ""


def tailscale_online():
    if installed_tailscale():
        try:
            status=network.ts_json("status","--json")
            return status.get("BackendState")=="Running" and bool(status.get("Self",{}).get("Online"))
        except (OSError, ValueError, AttributeError, subprocess.SubprocessError):
            pass
    return False


def offline_zip(report=print):
    """Use the build inventory, never scan user files when exporting an offline copy."""
    inventory = json.loads((BASE/"docs/distribution.json").read_text("utf8"))
    output = BASE.parent/f"AgentPocket-Windows-x64-Full-{paths.VERSION}.zip"
    if output.exists():
        raise FileExistsError(output)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        target = Path(tmp)/output.name
        with zipfile.ZipFile(target,"w") as z:
            for name, sha in inventory.items():
                path = BASE/name
                if (Path(name).is_absolute() or ".." in Path(name).parts or
                        not path.resolve().is_relative_to(BASE.resolve()) or file_hash(path)!=sha):
                    raise ValueError("Use a fresh, fully extracted standard ZIP")
                z.write(path, "AgentPocket/"+name, compress_type=zipfile.ZIP_DEFLATED)
            z.write(BASE/"docs/distribution.json","AgentPocket/docs/distribution.json")
            for key, item in BUNDLED.items():
                print(item.filename, flush=True)
                file = download(item, lambda **kw: report(kw["phase"], kw.get("received",0),kw.get("total",0)))
                if key=="tailscale":
                    verify_msi(file)
                z.write(file, "AgentPocket/offline/"+item.filename)
        if output.exists():
            raise FileExistsError(output)
        target.rename(output)
    Path(str(output)+".sha256").write_text(file_hash(output)+"  "+output.name+"\n","ascii")
    print(output)


class Manager:
    def __init__(self):
        self.lock = threading.RLock()
        self.state = {"busy":False}
        self.updates = {}
        self.failures = []
        self.apks = {}

    def report(self, **kw):
        with self.lock:
            self.state.update(kw)

    def status(self):
        with self.lock:
            return dict(self.state, updates={k:v.version for k,v in self.updates.items()},
                        failedChecks=self.failures.copy(), apks=list(self.apks))

    def start(self, action):
        with self.lock:
            if self.state["busy"]:
                return False
            self.state = dict(action=action, busy=True, phase="prepare", failed=[])
            threading.Thread(target=self.run,args=(action,),daemon=True).start()
            return True

    def check(self):
        with self.lock:
            self.updates.clear()
            self.failures.clear()
        with ThreadPoolExecutor(max_workers=5) as pool:
            tasks = {pool.submit(latest,k):k for k in (*BUNDLED, "app")}
            for task in as_completed(tasks):
                key = tasks[task]
                try:
                    item = task.result()
                except (OSError, httpx.HTTPError, KeyError, ValueError, TypeError, AttributeError, StopIteration):
                    with self.lock:
                        self.failures.append(key)
                    continue
                with self.lock:
                    self.updates[key] = item

    def install(self, key):
        if key in WINGET:
            # Windows handles publisher verification, location, consent and progress.
            winget = Path(os.environ["LOCALAPPDATA"])/"Microsoft/WindowsApps/winget.exe"
            cmd = "upgrade" if (agents.codex_exe if key=="codex" else agents.claude_exe)() else "install"
            self.report(phase="installer")
            subprocess.run([str(winget),cmd,"--id",WINGET[key],"--exact","--source","winget","--interactive"],
                           check=True, creationflags=subprocess.CREATE_NEW_CONSOLE)
            return
        item = self.updates.get(key) or BUNDLED[key]
        if key=="speech" and dictation.MODEL.parent==dictation.ACTIVE.parent and dictation.available():
            if dictation.MODEL.name[:10]>=item.version:
                return
        if key=="tailscale" and installed_tailscale():
            current = tailscale_version()
            if not current or version(current)>=version(item.version):
                raise ValueError("version")
        file = download(item, self.report)
        self.report(phase="verify")
        if key=="tailscale":
            verify_msi(file)
            self.report(phase="installer")
            result = subprocess.run([str(SYSTEM/"msiexec.exe"),"/i",str(file),"/norestart"])
            if result.returncode not in (0,3010):
                raise ValueError("installer")
            if result.returncode==3010:
                self.report(reboot=True)
        elif key=="speech":
            self.report(phase="unpack")
            install_model(file,item)
        else:
            with self.lock:
                self.apks[key] = item

    def run(self, action):
        failed = []
        try:
            if action=="check":
                self.report(phase="check")
                self.check()
            else:
                keys = [action]
                if action=="recommended":
                    keys = ([] if installed_tailscale() else ["tailscale"])
                    if not dictation.available() and not os.getenv("POCKET_SPEECH"):
                        keys.append("speech")
                for key in keys:
                    self.report(component=key,phase="prepare",received=0,total=0,attempt=1)
                    try:
                        self.install(key)
                    except Exception:
                        failed.append(key)
        except Exception:
            failed.append(action)
        finally:
            self.report(busy=False, phase="failed" if failed else "done", failed=failed)


manager = Manager()
