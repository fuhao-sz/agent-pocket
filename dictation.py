"""Decode a short PCM utterance on the primary PC. No recording is saved."""
from array import array
from functools import lru_cache
import io
from pathlib import Path
import sys
import os
import re
import secrets
import threading
import wave
import paths

from fastapi import HTTPException

ROOT=Path(__file__).parent if getattr(sys,"frozen",False) else paths.BUILD
MODEL=Path(os.getenv("POCKET_SPEECH") or (ROOT/"paraformer" if (ROOT/"paraformer/model.int8.onnx").exists() else paths.DATA/"paraformer"))
ACTIVE=paths.DATA/"models"/"active.txt"
if not os.getenv("POCKET_SPEECH") and ACTIVE.is_file():
    folder=ACTIVE.read_text("utf8").strip()
    if re.fullmatch(r"20\d\d-\d\d-\d\d-[a-f0-9]{12}",folder) and all(
            (ACTIVE.parent/folder/name).is_file() for name in ("model.int8.onnx","tokens.txt")):
        MODEL=ACTIVE.parent/folder
LIMIT=2_000_000
_lock=threading.Lock()


def available():
    return (MODEL/"model.int8.onnx").is_file() and (MODEL/"tokens.txt").is_file()


def load_model(folder):
    if not getattr(sys,"frozen",False) and str(ROOT/"asr") not in sys.path:
        sys.path.append(str(ROOT/"asr"))
    import sherpa_onnx
    return sherpa_onnx.OfflineRecognizer.from_paraformer(
        paraformer=str(folder/"model.int8.onnx"),tokens=str(folder/"tokens.txt"),num_threads=2)


@lru_cache(maxsize=1)
def recognizer():
    return load_model(MODEL)


def activate(staging, version):
    global MODEL
    if not all((staging/n).is_file() for n in ("model.int8.onnx","tokens.txt")):
        raise ValueError("incomplete model")
    load_model(staging)
    target=ACTIVE.parent/(version+"-"+secrets.token_hex(6))
    with _lock:
        staging.rename(target)
        marker=target.with_suffix(".tmp")
        marker.write_text(target.name,"utf8")
        marker.replace(ACTIVE)
        MODEL=target
        recognizer.cache_clear()


def transcribe(raw):
    if not available():
        raise HTTPException(503,"本机未安装听写模型，可使用键盘听写")
    try:
        with wave.open(io.BytesIO(raw),"rb") as f:
            n=f.getnframes()
            if (f.getframerate(),f.getnchannels(),f.getsampwidth())!=(16000,1,2) or not 1600<=n<=960000:
                raise ValueError
            data=f.readframes(n)
            if len(data)!=2*n:
                raise ValueError
    except (wave.Error,ValueError,EOFError):
        raise HTTPException(400,"没有收到有效语音，请重新说一遍") from None
    samples=array("h",data)
    if max(map(abs,samples))<100:
        raise HTTPException(400,"没有听清，请靠近麦克风重试")
    if not _lock.acquire(timeout=6):
        raise HTTPException(429,"听写繁忙，请稍后重试")
    try:
        model=recognizer()
        stream=model.create_stream()
        stream.accept_waveform(16000,[v/32768 for v in samples])
        model.decode_stream(stream)
        text=stream.result.text.strip()
    except (ImportError,RuntimeError,OSError):
        raise HTTPException(503,"本机听写服务不可用，可使用键盘听写") from None
    finally:
        _lock.release()
    if not text:
        raise HTTPException(400,"没有听清，请再说一次")
    return {"text":text}
