"""Pair a second Agent Pocket through its Tailscale HTTPS endpoint, per phone."""
import re
import secrets
import time
import base64
import threading

from fastapi import HTTPException, Response
from fastapi.responses import StreamingResponse
import httpx
from starlette.background import BackgroundTask

import desktop
import network

_allowed = re.compile(r"^(sessions(?:/(?:codex|claude)-[a-f0-9-]{36})?|projects|options|controls|quota|live/(?:codex|claude)-[a-f0-9-]{36}|task/(?:codex|claude)-[a-f0-9-]{36}/(?:pause|resume|stop)|uploads|outbox/[a-f0-9-]{32,36}/(?:cancel|fork)|goals/codex-[a-f0-9-]{36}/pause|start(?:/[a-f0-9-]{32,36})?|files/(?:codex|claude)-[a-f0-9-]{36}/[a-f0-9]{40})$")
_cache=(0,{})
_lock=threading.Lock()


def discover(refresh=False):
    global _cache
    with _lock:
        if not refresh and time.monotonic()<_cache[0]:
            return _cache[1]
        try:
            status=network.ts_json("status","--json")
        except Exception:
            return {}
        suffix=status.get("MagicDNSSuffix","").lower().strip(".")
        result={}
        for item in (status.get("Peer") or {}).values():
            name=item.get("DNSName","").lower().rstrip(".")
            if (not suffix.endswith(".ts.net") or not re.fullmatch(r"[a-z0-9-]+\."+re.escape(suffix),name)
                    or item.get("OS","").lower() in ("android","ios")):
                continue
            result[name]=dict(host=name,name=name.split(".")[0],online=bool(item.get("Online")))
        _cache=(time.monotonic()+20,result)
        return result


def origin(host):
    if host not in discover():
        raise HTTPException(409,"电脑不在当前 Tailscale 私网中")
    return f"https://{host}:{network.TS_PORT}"


def pair(host,code):
    url=origin(host)
    try:
        r=httpx.post(url+"/api/login",json={"code":code},timeout=10,trust_env=False,
                     headers={"Origin":url,"X-Pocket":"1","User-Agent":"Agent-Pocket-Bridge"})
    except httpx.HTTPError:
        raise HTTPException(502,"无法连接，请检查第二台电脑上的 Agent Pocket 和 Tailscale") from None
    cookie=r.cookies.get("__Host-pocket")
    if r.status_code!=200 or not cookie:
        raise HTTPException(403,"配对失败，请检查第二台电脑的配对码")
    return dict(id=secrets.token_hex(10),host=host,
                auth=base64.urlsafe_b64encode(desktop.dpapi(cookie.encode(),True)).decode())


def headers(peer):
    token=desktop.dpapi(base64.urlsafe_b64decode(peer["auth"]),False).decode()
    return {"Origin":origin(peer["host"]),"X-Pocket":"1","Cookie":"__Host-pocket="+token}


def forget(peer):
    try:
        url=origin(peer["host"])
        r=httpx.post(url+"/api/logout",headers=headers(peer),json={},timeout=5,trust_env=False)
        return r.status_code in (200,401)
    except (HTTPException,httpx.HTTPError):
        return False


def relay(peer, path, method, params, body, byte_range=None):
    if not _allowed.fullmatch(path):
        raise HTTPException(404)
    url=origin(peer["host"])
    h=headers(peer)
    if byte_range and path.startswith("files/"):
        h["Range"]=byte_range
    if body:
        h["Content-Type"]="application/octet-stream" if path=="uploads" else "application/json"
    client=httpx.Client(timeout=30,trust_env=False,follow_redirects=False)
    try:
        req=client.build_request(method,url+"/api/"+path,params=params,headers=h,content=body)
        r=client.send(req,stream=True)
    except httpx.HTTPError:
        client.close()
        raise HTTPException(502,"目标电脑离线或服务不可用，请切换电脑") from None
    def close():
        r.close()
        client.close()
    if r.status_code==401 or 300<=r.status_code<400:
        close()
        raise HTTPException(409,"目标电脑授权已失效，请在设备页重新配对")
    if path.startswith("live/") and r.is_success:
        return StreamingResponse(r.iter_raw(),media_type="text/event-stream",background=BackgroundTask(close))
    if path.startswith("files/") and r.is_success:
        meta={k:v for k,v in r.headers.items() if k in ("content-disposition","content-type",
              "content-length","content-range","accept-ranges")}
        return StreamingResponse(r.iter_raw(),status_code=r.status_code,headers=meta,
                                 background=BackgroundTask(close))
    try:
        return Response(r.read(),media_type="application/json",status_code=r.status_code)
    finally:
        close()
