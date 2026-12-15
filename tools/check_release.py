"""Verify the public file inventory and the contents of a standard Windows release."""
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import zipfile

ROOT=Path(__file__).resolve().parents[1]
PRIVATE={"devices.json","console.bin","folders.json","vapid.bin","auth.json",".env","credentials.json"}
EXCLUDED={".sqlite",".db",".pem",".pfx",".jsonl",".key",".onnx",".wav",".log",".apk",".msi",".bz2"}
DOCS={"README.md","README.zh-CN.md","PRIVACY.md","LICENSE","THIRD_PARTY.md","CHANGELOG.md",
      "CONTRIBUTING.md","SECURITY.md","docs/preview.png","docs/mobile.md","docs/mobile.zh-CN.md"}
DOCS.update(f"docs/{step}-{lang}.png" for step in ("assistant","connect","pair","alerts") for lang in ("zh","en"))


def verify(name):
    p=Path(name)
    if (p.name.lower() in PRIVATE or p.suffix.lower() in EXCLUDED or
        any(x in {"uploads","data",".git","node_modules","__pycache__"} for x in p.parts)):
        raise ValueError("Unexpected private or generated file: "+name)


def source():
    names=subprocess.check_output(["git","ls-files","-z"],cwd=ROOT).decode().strip("\0").split("\0")
    assert DOCS.issubset(names)
    for name in names:
        verify(name)
        p=ROOT/name
        if p.suffix.lower() in {".py",".md",".js",".cjs",".ps1",".cmd",".html",".json",".yml"}:
            text=p.read_text("utf8")
            if re.search(r"(?i)[a-z]:[\\/]users[\\/](?!public[\\/])[^\\/\s]+[\\/]|[a-z0-9-]+\.tail[a-f0-9]{5,}\.ts\.net",text):
                raise ValueError("Private machine path or network name in "+name)
    print("Source inventory OK",len(names))


def archive(path):
    digest=hashlib.sha256(path.read_bytes()).hexdigest()
    assert digest==Path(str(path)+".sha256").read_text().split()[0].lower()
    with zipfile.ZipFile(path) as z:
        assert z.testzip() is None
        names={n.replace("\\","/").removeprefix("AgentPocket/") for n in z.namelist()}
        inventory=json.loads(z.read("AgentPocket/docs/distribution.json"))
        assert {name for name in names if not name.endswith("/")}==set(inventory)|{"docs/distribution.json"}
        for name, expected in inventory.items():
            assert hashlib.sha256(z.read("AgentPocket/"+name)).hexdigest()==expected
        assert (DOCS|{"AgentPocket.exe","install.cmd","install.ps1","speech.ps1","prepare-full.cmd",
                       "_internal/web/index.html","_internal/web/en.json","_internal/licenses/Python.txt"}).issubset(names)
        for name in names:
            if name=="_internal/certifi/cacert.pem":
                # PyInstaller collects the public root CA bundle used by HTTPX.
                pem=z.read("AgentPocket/"+name)
                assert b"BEGIN CERTIFICATE" in pem and b"PRIVATE KEY" not in pem
                continue
            verify(name)
        for file in (ROOT/"web").rglob("*"):
            if file.is_file():
                assert z.read("AgentPocket/_internal/"+file.relative_to(ROOT).as_posix())==file.read_bytes()
    print("Standard package and checksum OK",digest)


if __name__=="__main__":
    source()
    if len(sys.argv)>1:
        archive(Path(sys.argv[1]))
