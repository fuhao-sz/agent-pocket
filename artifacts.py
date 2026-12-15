"""Expose files explicitly linked by an agent, within that session's project."""
from collections import OrderedDict
import mimetypes
import os
from pathlib import Path
import re
import secrets
import threading
from urllib.parse import unquote

from fastapi import HTTPException
from fastapi.responses import FileResponse

import agents
from bridge import folder

TYPES={"image":"png jpg jpeg webp gif bmp avif","video":"mp4 webm mov","audio":"wav mp3 m4a ogg",
       "pdf":"pdf","text":"txt md log csv json py js ts css xml yaml yml html"}
LINK=re.compile(r'!?\[[^\]\n]*\]\((<[^>\n]+>|(?:[^()\n]|\([^()\n]*\))+)\)|'
                r'\x60((?:[A-Za-z]:[/\\]|\.{1,2}[/\\])[^\x60\n]+)\x60|'
                r'(?<![\w:/])([A-Za-z]:[/\\][^\s\x60<>|*?"，。；、（）【】\]\)]+)')
BLOCKED={"credentials","id_rsa","id_ed25519","auth.json","devices.json","console.bin",
         "vapid.bin","desktop.ini","ntuser.dat","生图.txt"}
_cache=OrderedDict()
_lock=threading.Lock()


def allowed(raw, root):
    raw=unquote(raw.strip().strip("<>"))
    if raw.startswith("file:///"):
        raw=raw[8:] if os.name=="nt" else raw[7:]
    if raw.startswith("sandbox:"):
        raw=raw[8:]
    if re.match(r"^/[A-Za-z]:/",raw):
        raw=raw[1:]
    raw=re.sub(r"(?:#L\d+(?:-L?\d+)?|:\d+(?::\d+)?)$","",raw)
    if not raw or raw.startswith(("\\\\","//")) or ":" in raw[2:] or "\0" in raw:
        return None
    rel=Path(raw)
    if ".." in rel.parts or (rel.anchor and not rel.is_absolute()):
        return None
    path=root/rel
    if not path.is_relative_to(root) or not path.suffix:
        return None
    try:
        base=root
        for part in path.relative_to(root).parts:
            if part.startswith(".") or part.rstrip(" .")!=part:
                return None
            base=base/part
            if base.is_symlink() or (hasattr(base,"is_junction") and base.is_junction()):
                return None
        path=base.resolve(strict=True)
        if (not path.is_relative_to(root) or not path.is_file() or path.name.lower() in BLOCKED
                or path.suffix.lower() in {".pem",".key",".kdbx",".pfx",".p12",".sqlite",".db"}
                or path.stat().st_nlink>1):
            return None
        return path
    except (OSError, ValueError, RuntimeError):
        return None


def classify(path):
    return next((kind for kind, exts in TYPES.items() if path.suffix.lower()[1:] in exts.split()),"file")


def result_root(raw,row):
    """Codex stores its own visualizations outside cwd, under a dated thread directory."""
    if not row["id"].startswith("codex-"):
        return None
    sid=row["id"][6:]
    value=unquote(raw.strip().strip("<>"))
    if re.match(r"^/[A-Za-z]:/",value):
        value=value[1:]
    path=Path(value)
    if not agents.uid(sid) or not path.is_relative_to(agents.CODEX):
        return None
    parts=path.relative_to(agents.CODEX).parts
    if (len(parts)>=6 and parts[0]=="visualizations" and parts[4]==sid
            and re.fullmatch(r"\d{4}/\d{2}/\d{2}", "/".join(parts[1:4]))):
        root=agents.CODEX.joinpath(*parts[:5])
    elif len(parts)>=3 and parts[0]=="generated_images" and parts[1]==sid:
        root=agents.CODEX/"generated_images"/sid
    else:
        return None
    if classify(path) not in ("image","video","audio","pdf") or folder(root)!=root:
        return None
    return root


def register(sid, path, root):
    stat=path.stat()
    stamp=(stat.st_size,stat.st_mtime_ns,stat.st_ino)
    with _lock:
        key=(sid,path,root,stamp)
        if key not in _cache:
            _cache[key]=secrets.token_hex(20)
        _cache.move_to_end(key)
        if len(_cache)>2048:
            _cache.popitem(last=False)
        token=_cache[key]
    return dict(id=token,name=path.name,size=stat.st_size,kind=classify(path))


def enrich(row):
    events=[dict(e) for e in row.get("events",[])]
    root=folder(row.get("cwd"))
    for event in events:
        if event["role"]!="agent":
            continue
        files={}
        readable=[]
        offset=0
        for m in LINK.finditer(event["text"]):
            raw=next(g for g in m.groups() if g is not None)
            target=result_root(raw,row) or root
            path=allowed(raw,target) if target else None
            if path:
                try:
                    files[path]=register(row["id"],path,target)
                    readable.append(event["text"][offset:m.start()])
                    if m.group(1) and not m.group().startswith("!"):
                        readable.append(m.group().split("](",1)[0][1:])
                    elif not m.group(1):
                        readable.append(path.name)
                    offset=m.end()
                except OSError:
                    continue
            if len(files)>=20:
                break
        if files:
            event["files"]=list(files.values())
            event["display"]=("".join(readable)+event["text"][offset:]).strip()
    return events


def serve(sid, token, row, download=False):
    with _lock:
        match=next((k for k,v in _cache.items() if v==token and k[0]==sid),None)
    if not match or not row:
        raise HTTPException(404,"附件不存在或已过期")
    _,path,root,stamp=match
    try:
        if (root not in (folder(row["cwd"]),result_root(str(path),row)) or allowed(str(path),root)!=path):
            raise HTTPException(404,"附件不可用")
        st=path.stat()
        if (st.st_size,st.st_mtime_ns,st.st_ino)!=stamp:
            raise HTTPException(410,"文件已更新，请刷新会话")
    except OSError:
        raise HTTPException(404,"附件已移除") from None
    kind=classify(path)
    inline=not download and kind!="file"
    mime=mimetypes.guess_type(path.name)[0] if inline else None
    if inline and kind=="text":
        mime="text/plain"
    return FileResponse(path,filename=path.name,media_type=mime or "application/octet-stream",
        content_disposition_type="inline" if inline else "attachment",
        headers={"Cross-Origin-Resource-Policy":"same-origin","Cache-Control":"private,no-store"})
