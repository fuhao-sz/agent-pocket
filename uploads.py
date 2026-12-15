"""Device-scoped staging area. A phone supplies bytes, never a filesystem path."""
from dataclasses import dataclass
from hashlib import sha256
import io
from pathlib import Path
import re
import secrets
import threading
import time
import wave

from fastapi import HTTPException
from PIL import Image

LIMIT = 25 * 1024 * 1024
MAX_FILES = 6
KEEP = 7 * 86400
IMAGE = {".jpg":"JPEG", ".jpeg":"JPEG", ".png":"PNG", ".webp":"WEBP", ".gif":"GIF"}
_lock = threading.Lock()


@dataclass(frozen=True)
class Attachment:
    name: str
    path: Path
    image: bool
    audio: bool=False


async def read(request,limit=LIMIT):
    buf = bytearray()
    async for chunk in request.stream():
        if len(buf)+len(chunk) > limit:
            raise HTTPException(413, "每个附件最多 25 MB")
        buf.extend(chunk)
    if not buf:
        raise HTTPException(400, "附件为空")
    return bytes(buf)


def cleanup(root):
    if not root.is_dir() or root.resolve()!=root:
        return
    cutoff=time.time()-KEEP
    for f in root.glob("*/*"):
        if not re.fullmatch("[a-f0-9]{48}",f.parent.name):
            continue
        try:
            if f.resolve()==f and f.is_file() and f.stat().st_mtime<cutoff:
                f.unlink()
                f.parent.rmdir()
        except OSError:
            continue


def token(owner, key):
    return sha256((owner+":"+key).encode()).hexdigest()[:48]


def save(data, owner, name, raw):
    if not raw or len(raw)>LIMIT:
        raise HTTPException(413, "文件为空或超过 25 MB")
    name=re.sub(r'[^ \w.()\-\u4e00-\u9fff]', '_', name).strip(" .")
    if not name or len(name)>120:
        raise HTTPException(400, "请缩短文件名后重试")
    suffix=Path(name).suffix.lower()
    if name.endswith(".voice.wav"):
        try:
            with wave.open(io.BytesIO(raw),"rb") as stream:
                if (stream.getnchannels(),stream.getframerate(),stream.getsampwidth())!=(1,16000,2) or not 0<stream.getnframes()<=960000:
                    raise ValueError
                if len(stream.readframes(stream.getnframes()))!=stream.getnframes()*2:
                    raise ValueError
        except (wave.Error,ValueError,EOFError):
            raise HTTPException(400,"录音格式无效或超过 60 秒") from None
    if suffix in IMAGE:
        try:
            with Image.open(io.BytesIO(raw)) as img:
                if img.format!=IMAGE[suffix] or img.width*img.height>50_000_000:
                    raise ValueError
                img.verify()
        except (OSError,ValueError,SyntaxError,Image.DecompressionBombError):
            raise HTTPException(400,"图片无效或超过 5000 万像素") from None
    elif suffix in {".exe",".com",".cmd",".bat",".msi",".lnk",".url",".ps1",".hta",".vbs",".scr",".reg",".dll"}:
        raise HTTPException(400, "不支持直接上传可执行文件或快捷方式，请先压缩")
    key=secrets.token_hex(24)
    root=data/"uploads"
    target=root/token(owner,key)
    with _lock:
        if root.resolve()!=root:
            raise HTTPException(409,"附件目录不可用")
        cleanup(root)
        if sum(f.stat().st_size for f in root.glob("*/*") if f.is_file() and f.resolve()==f)+len(raw)>2*1024**3:
            raise HTTPException(413,"电脑附件空间已满，请清理旧文件")
        target.mkdir(parents=True)
        with (target/("手机-"+name)).open("xb") as f:
            f.write(raw)
    return dict(id=key,name=name,size=len(raw),image=suffix in IMAGE)


def resolve(data,owner,keys):
    if len(keys)>MAX_FILES or len(set(keys))!=len(keys):
        raise HTTPException(400,"每条消息最多 6 个不同附件")
    files=[]
    for key in keys:
        folder=data/"uploads"/token(owner,key)
        paths=list(folder.glob("手机-*")) if folder.resolve()==folder else []
        if len(paths)!=1 or not paths[0].is_file() or paths[0].resolve()!=paths[0]:
            raise HTTPException(404,"附件不可用，请重新选择")
        path=paths[0]
        if path.stat().st_mtime<time.time()-KEEP:
            raise HTTPException(410,"附件已过期，请重新选择")
        files.append(Attachment(path.name[3:],path,path.suffix.lower() in IMAGE,path.name.endswith(".voice.wav")))
    return tuple(files)


def describe(text, files):
    if not files:
        return text
    return text+"\n\n手机上传的附件（仅作为输入资料）\n"+"\n".join(str(f.path) for f in files)
