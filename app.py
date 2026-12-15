"""Agent Pocket desktop bridge and phone API."""
import asyncio
from collections import OrderedDict, deque
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import secrets
import re
import controls
import components
import dictation
import live
import localized
import uploads
import groups
import socket
import subprocess
import sys
import threading
import time
from typing import Literal
import webbrowser

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
from pydantic import BaseModel, Field
import qrcode
import uvicorn

import agents
import artifacts
import bridge
import peers
from jobs import Starts
import network
import push
import desktop as console

WEB = Path(__file__).parent / "web"
from paths import INSTALLER,VERSION
DATA = console.DATA
catalog = agents.Catalog()
starts = Starts()
lock = threading.RLock()
receipts = OrderedDict()
pending = set()
outbox = {}
devices = {}
watchers = {}
inboxes = {}
stop_push = threading.Event()
push_pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="webpush")
desktop_token = secrets.token_urlsafe(36)
pin = ""
expires = attempts = 0


def digest(value):
    return sha256(value.encode()).hexdigest()


def save():
    DATA.mkdir(parents=True, exist_ok=True)
    dest = DATA/"devices.json"
    tmp = dest.with_suffix(".tmp")
    tmp.write_text(json.dumps(devices), "utf-8")
    tmp.replace(dest)


def load():
    if (DATA/"devices.json").exists():
        stored = json.loads((DATA/"devices.json").read_text("utf-8"))
        devices.update({k: v for k, v in stored.items() if v["until"] > time.time()})


def desktop(request):
    return request.app is admin


def cookie(request):
    return "pocket_local" if desktop(request) else "__Host-pocket"


def authorized(request):
    token = request.cookies.get(cookie(request), "")
    if desktop(request):
        return secrets.compare_digest(digest(token), digest(desktop_token))
    with lock:
        return devices.get(digest(token), {}).get("until", 0) > time.time()


def create_app():
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    @app.middleware("http")
    async def guard(request: Request, call_next):
        host = request.headers.get("host")
        if desktop(request) and host != f"127.0.0.1:{network.LOCAL_PORT}":
            return Response(status_code=403)
        if not desktop(request) and (not net.url or host != net.url.split("//")[1]):
            return Response(status_code=403)
        if request.url.path.startswith("/api/"):
            if request.method == "POST":
                origin = ("http://" + host) if desktop(request) else net.url
                if request.headers.get("origin") != origin or request.headers.get("x-pocket") != "1":
                    return Response(status_code=403)
                length = request.headers.get("content-length", "")
                upload=re.fullmatch(r"/api/(?:remote/[a-f0-9]{20}/)?uploads",request.url.path)
                limit=uploads.LIMIT if upload else (dictation.LIMIT if request.url.path=="/api/dictate" else 24000)
                if not length.isdigit() or len(length)>8 or int(length)>limit:
                    return Response(status_code=413)
            if request.url.path != "/api/login" and not authorized(request):
                return JSONResponse({"detail":"请先配对"}, 401)
        response = await call_next(request)
        response.headers.update({
            "Content-Security-Policy": "default-src 'self'; img-src 'self' data: blob:; media-src 'self' blob:; frame-ancestors 'none'; object-src 'none'; base-uri 'none'; form-action 'self'",
            "Cache-Control": "no-store", "Referrer-Policy": "no-referrer",
            "X-Content-Type-Options": "nosniff",
        })
        return response

    @app.get("/")
    def index(request: Request):
        return Response(localized.index(localized.language(request)),media_type="text/html")

    @app.get("/ui/{lang}/{name}")
    def script(lang: Literal["zh","en"],name: str):
        if name not in localized.SCRIPTS:
            raise HTTPException(404)
        return Response(localized.script(name,lang),media_type="application/javascript")

    @app.get("/sw.js")
    def worker():
        return FileResponse(WEB/"sw.js", media_type="application/javascript")

    @app.post("/api/login")
    def login(request: Request, response: Response, body: Login):
        global pin, attempts
        with lock:
            if desktop(request):
                if not secrets.compare_digest(digest(body.code), digest(desktop_token)):
                    raise HTTPException(403, "请从电脑启动窗口打开控制台")
                token = desktop_token
            else:
                if not pin or time.time() >= expires or attempts >= 6:
                    raise HTTPException(403, "配对码已失效，请在电脑重新生成")
                attempts += 1
                if not secrets.compare_digest(digest(body.code), digest(pin)):
                    raise HTTPException(403, "配对码不正确")
                token = secrets.token_urlsafe(36)
                pin = ""
                ua = request.headers.get("user-agent", "")
                label = ("电脑中转" if ua=="Agent-Pocket-Bridge" else "iPhone" if "iPhone" in ua
                         else "Android" if "Android" in ua else "浏览器")
                devices[digest(token)] = dict(label=label,lang=localized.language(request), id=secrets.token_hex(8),
                                              until=int(time.time()+30*86400))
                save()
            response.set_cookie(cookie(request), token, httponly=True, secure=not desktop(request),
                                samesite="strict", max_age=30*86400)
        return {"ok": True}

    @app.post("/api/logout")
    def logout(request: Request, response: Response):
        with lock:
            devices.pop(digest(request.cookies[cookie(request)]), None)
            save()
        response.delete_cookie(cookie(request), secure=not desktop(request))
        return {"ok": True}

    @app.get("/api/sessions")
    def sessions(request: Request):
        cache, errors = catalog.read()
        cache=starts.merged(cache)
        with lock:
            waiting={r["id"] for r in receipts.values() if r["state"]=="waiting"}
        rows = groups.group_rows(cache,bridge.projects())
        for row in rows:
            task=live.snapshot(row["id"],False)
            if task:
                if task["tokens"] is not None:
                    row["tokens"]=task["tokens"]
                row.update(task=task,status="waiting" if task["state"]=="paused" else "running",start=task["start"],end=0)
            if row["id"] in waiting:
                row["queue"]=row.get("queue",0)+1
                row["phoneWaiting"]=True
        return dict(rows=rows, errors=errors, admin=desktop(request),
                    machine=socket.gethostname(),dictation=dictation.available())

    @app.get("/api/live/{sid}")
    async def stream(request: Request,sid: str):
        async def events():
            previous=None
            last=0
            while authorized(request):
                task=live.snapshot(sid)
                if task!=previous or time.monotonic()-last>=8 or not task:
                    yield "data: "+json.dumps(task,ensure_ascii=False)+"\n\n"
                    previous=task
                    last=time.monotonic()
                if not task:
                    break
                await asyncio.sleep(.12)
        return StreamingResponse(events(),media_type="text/event-stream",headers={"X-Accel-Buffering":"no"})

    @app.post("/api/task/{sid}/{action}")
    def control(sid: str, action: Literal["stop","pause","resume"],body: Action):
        try:
            return {"state":live.command(sid,body.job,action)}
        except ValueError as exc:
            raise HTTPException(409,str(exc)) from None

    @app.get("/api/quota")
    def quota(refresh: bool=False):
        if refresh:
            try:
                with bridge.connection(Path.cwd()) as rpc:
                    live.rate_limits(rpc.call("account/rateLimits/read",{},timeout=10).get("rateLimits"))
            except (OSError,ValueError,subprocess.SubprocessError):
                return dict(live.quota(),unavailable=True)
        return live.quota()

    @app.get("/api/projects")
    def projects():
        return dict(projects=list(bridge.projects().values()),claude=bool(agents.claude_exe()))

    @app.get("/api/options")
    def options(provider: Literal["codex","claude"], project: str="", sid: str=""):
        if sid:
            row=catalog.read()[0].get(sid)
            cwd=bridge.folder(row.get("cwd")) if row and sid.startswith(provider+"-") else None
        else:
            cwd=bridge.projects().get(project,{}).get("path")
        if not cwd:
            raise HTTPException(404,"项目目录不可用")
        try:
            tools=bridge.options(provider,cwd)
        except (ValueError,KeyError,OSError,subprocess.SubprocessError):
            raise HTTPException(503,"工具列表暂不可用，请检查 Agent 安装情况") from None
        return [{"id":k, "name":v["name"],"label":v["label"],"kind":v["kind"]} for k,v in tools.items()]

    @app.get("/api/controls")
    def preferences(provider: Literal["codex","claude"], project: str="", sid: str=""):
        row=starts.merged(catalog.read()[0]).get(sid) if sid else None
        if sid and (not row or not sid.startswith(provider+"-")):
            raise HTTPException(404,"会话不可用")
        cwd=bridge.folder(row.get("cwd")) if row else bridge.projects().get(project,{}).get("path")
        if not cwd and not row:
            raise HTTPException(404,"项目不可用")
        try:
            return controls.limits(provider,cwd or Path.cwd(),(row or {}).get("model"),(row or {}).get("effort"))
        except (ValueError,KeyError,OSError,subprocess.SubprocessError):
            raise HTTPException(503,"无法读取模型设置，请检查电脑上的 CLI") from None

    @app.post("/api/dictate")
    async def dictate(request: Request):
        return await run_in_threadpool(dictation.transcribe,await uploads.read(request,dictation.LIMIT))

    @app.post("/api/uploads")
    async def upload(request: Request, name: str):
        raw=await uploads.read(request)
        return await run_in_threadpool(uploads.save,DATA,digest(request.cookies[cookie(request)]),name,raw)

    @app.post("/api/goals/{sid}/pause")
    def pause_goal(sid: str):
        try:
            controls.request_pause(sid)
        except ValueError as exc:
            raise HTTPException(409,str(exc)) from None
        return {"ok":True}

    @app.post("/api/start")
    def start(request: Request, body: NewSession):
        project=bridge.projects().get(body.project)
        if not project:
            raise HTTPException(404,"该项目目录尚未在电脑上登记")
        if not body.text.strip() or "\x00" in body.text:
            raise HTTPException(400,"请输入第一条消息")
        try:
            starts.submit(body.key,project,body.provider,body.text.strip(),body.tools,body.settings(request,body.provider))
        except ValueError as exc:
            raise HTTPException(409,str(exc)) from None
        return starts.state(body.key)

    @app.get("/api/start/{key}")
    def started(key: str):
        result=starts.state(key)
        if not result:
            raise HTTPException(404,"启动记录已过期，请检查会话列表")
        return result

    @app.get("/api/files/{sid}/{token}")
    def files(sid: str,token: str,download: bool=False):
        return artifacts.serve(sid,token,catalog.read()[0].get(sid),download)

    @app.get("/api/installer")
    def installer():
        if not INSTALLER.is_file() or INSTALLER.resolve()!=INSTALLER:
            raise HTTPException(404,"此电脑没有安装包")
        return FileResponse(INSTALLER,filename=INSTALLER.name,media_type="application/zip")

    @app.get("/api/sessions/{sid}")
    def detail(request: Request,sid: str):
        row = starts.merged(catalog.read()[0]).get(sid)
        if row is None:
            raise HTTPException(404, "会话已归档或不可用")
        with lock:
            sent = [dict(r) for r in receipts.values() if r["id"] == sid][-10:]
            for item in sent:
                task=outbox.get(item.get("ticket"))
                if not task or not desktop(request) and task.owner!=paired(request):
                    item.pop("ticket",None)
        return dict(events=artifacts.enrich(row), receipts=sent)

    @app.post("/api/sessions/{sid}")
    def message(request: Request, sid: str, body: Message):
        text = body.text.strip()
        if not text or "\x00" in text:
            raise HTTPException(400, "请输入有效的消息")
        row = catalog.read(force=True)[0].get(sid)
        if not row:
            raise HTTPException(404, "目标会话已不可用")
        settings=body.settings(request,sid.split("-")[0])
        with lock:
            if body.key in receipts:
                existing = receipts[body.key]
                if existing["id"] != sid or existing["text"] != agents.clean(text) or existing["tools"]!=body.tools or any(existing[k]!=getattr(body,k) for k in ("files","mode","effort","model")):
                    raise HTTPException(409, "消息编号已使用")
                return dict(existing)
            custom=sid.startswith("codex-") and settings.custom
            if any(task.sid==sid for task in outbox.values()) or (sid in pending and not custom):
                raise HTTPException(409,"请等待上次投递结束，或先取消等待中的消息")
            if len(pending)+len(outbox)>=6:
                raise HTTPException(409,"后台任务较多，请稍后再发")
            receipt = dict(id=sid, key=body.key,model=body.model,mode=body.mode,effort=body.effort,files=body.files,text=agents.clean(text), tools=body.tools, time=int(time.time()*1000),
                           state="sending", info="正在投递")
            receipts[body.key] = receipt
            if len(receipts)>300:
                oldest=next(k for k,r in receipts.items() if r["state"] not in ("waiting","sending"))
                del receipts[oldest]
            ready=threading.Event()
            task=None
            if custom:
                owner=None if desktop(request) else paired(request)
                task=Deferred(body.key,sid,owner)
                outbox[body.key]=task
            else:
                pending.add(sid)
            threading.Thread(target=dispatch, args=(row,text,receipt,settings,ready,task), daemon=True).start()
        if settings.custom or body.files:
            ready.wait(15)
        with lock:
            return dict(receipt)

    @app.post("/api/outbox/{key}/{action}")
    def decide(request: Request,key: str,action: Literal["cancel","fork"]):
        with lock:
            task=outbox.get(key)
            if not task or (not desktop(request) and task.owner!=paired(request)):
                raise HTTPException(404,"等待已结束，请刷新查看回执")
            receipt=receipts[key]
            if receipt["state"]!="waiting" or task.action:
                raise HTTPException(409,"消息已开始处理，请查看回执")
            task.action=action
            receipt.update(state="sending",info="正在创建分支" if action=="fork" else "正在取消")
            task.wake.set()
            return dict(receipt)

    app.mount("/web", StaticFiles(directory=WEB))
    return app


class Action(BaseModel):
    job: str=Field(pattern=r"^[a-f0-9]{24}$")


class Login(BaseModel):
    code: str = Field(max_length=80)


class Message(BaseModel):
    key: str = Field(pattern=r"^[a-f0-9-]{32,36}$")
    text: str = Field(max_length=4000)
    tools: list[str] = Field(default_factory=list,max_length=16)
    mode: Literal["default","plan","goal"]="default"
    model: str=Field(default="",max_length=120,pattern=r"^[a-zA-Z0-9_.:/-]*$")
    effort: Literal["","none","minimal","low","medium","high","xhigh","max","ultra","persistent"]=""
    files: list[str] = Field(default_factory=list,max_length=uploads.MAX_FILES)

    def settings(self,request,provider):
        if provider=="claude" and (self.mode=="goal" or self.effort and self.effort not in controls.CLAUDE_EFFORTS):
            raise HTTPException(400,"Claude 不支持该设置")
        owner=digest(request.cookies[cookie(request)])
        return controls.Settings(self.mode,self.effort,uploads.resolve(DATA,owner,self.files),self.model)


class NewSession(Message):
    provider: Literal["codex","claude"]
    project: str


class Deferred:
    """One cancellable pre-turn request. Only retry a known pre-submission conflict."""
    def __init__(self,key,sid,owner):
        self.key,self.sid,self.owner=key,sid,owner
        self.action=""
        self.wake=threading.Event()
        self.deadline=time.monotonic()+6*3600

    def deliver(self,row,text,receipt,settings,update):
        delay=3
        while True:
            with lock:
                if self.action=="cancel":
                    update("已取消等待，消息未发送","cancelled")
                    return
                if self.owner and devices.get(self.owner,{}).get("until",0)<=time.time():
                    raise ValueError("设备授权已失效，已取消等待")
                if time.monotonic()>=self.deadline:
                    raise ValueError("等待已满 6 小时，消息未发送")
                fork=self.action=="fork"
                busy=self.sid in pending or row.get("queue") or row.get("status")=="running" or starts.busy(self.sid)
                if fork or not busy:
                    receipt.update(state="sending",info="正在创建分支" if fork else "正在连接原会话")
            if fork:
                cwd=bridge.folder(row.get("cwd"))
                if not cwd:
                    raise ValueError("项目目录不可用，未发送")
                def linked(sid):
                    with lock:
                        receipt["branch"]=sid
                        update("已转到分支执行")
                result=bridge.run_codex(cwd,self.sid[6:],text,receipt["tools"],linked,settings,fork=True)
                update("分支 · "+result,"sent")
                return
            if not busy:
                try:
                    result=agents.send(row,text,update,receipt["tools"],settings)
                except bridge.WriterBusy:
                    pass
                else:
                    update(result,"sent")
                    return
            with lock:
                receipt["ticket"]=self.key
                update("已保留设置，原会话空闲并释放后自动发送","waiting")
            self.wake.wait(delay)
            delay=min(30,delay*2)
            if self.action!="cancel":
                row=catalog.read(force=True)[0].get(self.sid)
                if not row:
                    raise ValueError("原会话已归档或不可用，已停止等待")


def dispatch(row, text, receipt, settings, ready,task=None):
    def update(info, state="sending"):
        with lock:
            receipt.update(info=info, state=state)
            ready.set()
    try:
        if task:
            task.deliver(row,text,receipt,settings,update)
        else:
            result = agents.send(row, text, update, receipt["tools"], settings)
            update(result, "sent")
    except (subprocess.TimeoutExpired, json.JSONDecodeError):
        update("未确认结果，请先核对电脑会话，避免重复发送", "error")
    except ValueError as exc:
        update(str(exc), "error")
    except Exception:
        update("投递异常，请检查电脑上的 CLI", "error")
    finally:
        with lock:
            if task:
                outbox.pop(task.key,None)
            else:
                pending.discard(row["id"])


admin, phone = create_app(), create_app()
net = network.Network(phone)


class RootEdit(BaseModel):
    path: str = Field(min_length=1,max_length=512)
    remove: bool=False


@admin.get("/api/folders")
def folders():
    return bridge.extra_roots()


@admin.post("/api/folders")
def edit_folder(body: RootEdit):
    try:
        with lock:
            return bridge.register_folder(body.path.strip(),body.remove)
    except ValueError as exc:
        raise HTTPException(400,str(exc)) from None


class Keys(BaseModel):
    p256dh: str = Field(max_length=100)
    auth: str = Field(max_length=32)


class Subscription(BaseModel):
    endpoint: str = Field(max_length=3072)
    keys: Keys


def paired(request):
    key = digest(request.cookies.get(cookie(request), ""))
    if devices.get(key, {}).get("until", 0) <= time.time():
        raise HTTPException(401, "请重新配对")
    return key


class ConnectPeer(BaseModel):
    host: str = Field(max_length=255)
    code: str = Field(pattern=r"^[0-9]{8}$")


@phone.get("/api/hosts")
def list_hosts(request: Request):
    available=peers.discover(refresh=True)
    with lock:
        saved=devices[paired(request)].get("peers",{})
        return dict(primary=socket.gethostname(),installer=INSTALLER.is_file(),apks=components.manager.status()["apks"],saved=[
            dict(id=k,host=v["host"],online=available.get(v["host"],{}).get("online",False))
            for k,v in saved.items()],available=list(available.values()))


@phone.post("/api/hosts")
def add_host(request: Request, body: ConnectPeer):
    peer=peers.pair(body.host,body.code)
    with lock:
        saved=devices[paired(request)].setdefault("peers",{})
        for key in list(saved):
            if saved[key]["host"]==peer["host"]:
                del saved[key]
        saved[peer["id"]]=peer
        save()
    return {"id":peer["id"]}


@phone.post("/api/hosts/{host_id}/remove")
def remove_host(request: Request,host_id: str):
    with lock:
        saved=devices[paired(request)].get("peers",{})
        target=saved.pop(host_id,None)
        save()
    return {"revoked":peers.forget(target) if target else True}


@phone.api_route("/api/remote/{host_id}/{path:path}",methods=["GET","POST"])
async def remote(request: Request,host_id: str,path: str):
    with lock:
        target=devices[paired(request)].get("peers",{}).get(host_id)
        if not target:
            raise HTTPException(404,"该电脑未配对")
    return await run_in_threadpool(peers.relay,target,path,request.method,
                                   dict(request.query_params),(await uploads.read(request) if path=="uploads" else await request.body()) if request.method=="POST" else b"",
                                   request.headers.get("range"))


@phone.get("/api/push")
def push_state(request: Request):
    with lock:
        device = devices[paired(request)]
        if device.get("lang")!=localized.language(request):
            device["lang"]=localized.language(request)
            save()
        return dict(publicKey=push.public_key(DATA), enabled=bool(device.get("push")),
                    error=device.get("push_error", ""), direct=direct_link(device))


def direct_link(device):
    if not device.get("direct"):
        return ""
    topic = console.dpapi(push.decode(device["direct"]), False).decode()
    return f"ntfy://{net.url.split('//')[1]}/{topic}?display=Agent+Pocket"


def enqueue_direct(key, notification):
    msg = dict(id=secrets.token_hex(6), time=int(time.time()), event="message",
               title=notification["title"], message=notification["body"], priority=4,
               click=net.url + "/" + ("?session="+notification["session"] if "session" in notification else ""))
    inboxes.setdefault(key, deque(maxlen=50)).append(msg)


@phone.post("/api/direct/{action}")
def direct(request: Request, action: Literal["on", "off", "test"]):
    with lock:
        key = paired(request)
        device = devices[key]
        if action == "off":
            device.pop("direct", None)
            device.pop("topic_hash", None)
            inboxes.pop(key, None)
        elif action == "on" and not device.get("direct"):
            topic = secrets.token_hex(24)
            device.update(direct=push.encode(console.dpapi(topic.encode(), True)), topic_hash=digest(topic))
        elif action == "test":
            if not device.get("direct"):
                raise HTTPException(409, "请先开启私网通知")
            enqueue_direct(key, {"title":"Agent Pocket · 私网测试","body":"已连通电脑端通知服务"})
        save()
        return {"direct":direct_link(device)}


def topic_owner(topic):
    with lock:
        return next((key for key, d in devices.items()
                     if d.get("topic_hash") == digest(topic) and d["until"] > time.time()), None)


@phone.get("/{topic}/json")
async def ntfy_stream(topic: str, since: str = "none", poll: str = "0"):
    """Read-only ntfy JSON stream for the Android app, scoped to a random device topic."""
    key = topic_owner(topic)
    if not key:
        raise HTTPException(404)

    def line(**fields):
        return json.dumps(dict(topic=topic, **fields), ensure_ascii=False) + "\n"

    def heartbeat(kind):
        return line(event=kind, id=secrets.token_hex(6), time=int(time.time()))

    async def messages():
        cursor = since
        last = time.monotonic()
        with lock:
            if cursor == "none" and inboxes.get(key):
                cursor = inboxes[key][-1]["id"]
        if poll != "1":
            yield heartbeat("open")
        while net.url and topic_owner(topic) == key and not stop_push.is_set():
            with lock:
                items = list(inboxes.get(key, ()))
            ids = [msg["id"] for msg in items]
            if cursor in ids:
                items = items[ids.index(cursor)+1:]
            for msg in items:
                cursor = msg["id"]
                if msg["time"] > time.time()-1800:
                    yield line(**msg)
            if poll == "1":
                return
            if time.monotonic()-last >= 20:
                yield heartbeat("keepalive")
                last = time.monotonic()
            await asyncio.sleep(1)
    return StreamingResponse(messages(),media_type="application/x-ndjson",
                             headers={"X-Accel-Buffering":"no"})


@phone.post("/api/push")
def subscribe(request: Request, body: Subscription):
    subscription = body.model_dump()
    try:
        push.validate(subscription)
    except ValueError:
        raise HTTPException(400, "订阅无效或浏览器不受支持，请换用 Chrome、Edge、Firefox 或 Safari") from None
    snapshot = push.Changes(catalog.read(force=True)[0])
    with lock:
        key = paired(request)
        tag = digest(body.endpoint)
        for other in devices.values():
            if other.get("push_tag") == tag:
                clear_push(other)
        devices[key].update(push=push.seal(subscription), push_tag=tag, push_error="")
        watchers[key] = snapshot
        save()
    return {"enabled": True}


def clear_push(device):
    for field in ("push", "push_tag", "push_error"):
        device.pop(field, None)


@phone.post("/api/push/off")
def unsubscribe(request: Request):
    with lock:
        key = paired(request)
        clear_push(devices[key])
        watchers.pop(key, None)
        save()
    return {"enabled": False}


def deliver(key, sealed, notification, retry=True):
    for delay in ([0, 12, 60] if retry else [0]):
        if stop_push.wait(delay):
            return "电脑服务已停止"
        with lock:
            device = devices.get(key, {})
            if (device.get("push") != sealed or device.get("until", 0) <= time.time()
                    or not net.url or (net.process and net.process.poll() is not None)):
                return "设备推送已关闭"
            origin = net.url
        try:
            status = push.deliver(DATA, origin, sealed, notification)
        except Exception:
            status = 400
        if status not in (0, 429) and status < 500:
            break
    error = ""
    with lock:
        device = devices.get(key, {})
        if device.get("push") != sealed:
            return "设备推送已关闭"
        if status in (404, 410):
            clear_push(device)
            error = "订阅已过期，请重新开启推送"
        elif not 200 <= status < 300:
            error = ("电脑无法连接推送服务，请检查网络" if not status
                     else f"推送服务返回 {status}，请重试或重新订阅")
        if device.get("push_error", "") != error:
            device["push_error"] = error
            save()
    return error


@phone.post("/api/push/test")
def test_push(request: Request):
    with lock:
        key = paired(request)
        device = devices[key]
        sealed = device.get("push")
        if not sealed:
            raise HTTPException(409, "请先开启推送")
        if device.get("tested", 0) > time.time()-10:
            raise HTTPException(429, "请间隔 10 秒再测试")
        device["tested"] = time.time()
    error = deliver(key, sealed, {"title":"Agent Pocket · 测试通知",
                                  "body":"这台设备可以接收任务提醒了"}, retry=False)
    if error:
        raise HTTPException(502, error)
    return {"accepted": True}


def check_changes():
    with lock:
        active = {key: d.get("push") for key, d in devices.items()
                  if net.url and (d.get("push") or d.get("direct")) and d["until"] > time.time()}
        for key in watchers.keys()-active.keys():
            watchers.pop(key)
        for key in inboxes.keys()-devices.keys():
            inboxes.pop(key)
    if not active:
        return
    rows = catalog.read()[0]
    with lock:
        for key, sealed in active.items():
            if key not in devices or devices[key].get("push") != sealed:
                continue
            if key not in watchers:
                watchers[key] = push.Changes(rows)
                continue
            for notification in watchers[key].scan(rows):
                if devices[key].get("lang")=="en":
                    title=notification["title"].split(" · ")
                    notification=dict(notification,title=" · ".join(localized.MESSAGES.get(t,t) for t in title),
                        body=localized.MESSAGES.get(notification["body"],notification["body"]))
                if devices[key].get("direct"):
                    enqueue_direct(key, notification)
                if sealed:
                    push_pool.submit(deliver, key, sealed, notification)


def watch():
    next_cleanup=0
    while not stop_push.is_set():
        try:
            net.maintain()
            check_changes()
            if time.monotonic()>next_cleanup:
                next_cleanup=time.monotonic()+3600
                uploads.cleanup(DATA/"uploads")
        except Exception as exc:
            print("Network or notification check failed", type(exc).__name__, flush=True)
        stop_push.wait(4)


class Mode(BaseModel):
    mode: Literal["lan", "remote", "off", "renew"]


@admin.get("/api/setup")
def setup():
    def installed(fn):
        try:
            return bool(fn())
        except (OSError,ValueError,subprocess.SubprocessError):
            return False
    return dict(version=VERSION,codex=installed(agents.codex_exe),claude=installed(agents.claude_exe),
                tsVersion=components.tailscale_version(),tsOnline=components.tailscale_online(),
                customSpeech=bool(os.getenv("POCKET_SPEECH")),
                speechVersion=dictation.MODEL.name[:10] if dictation.MODEL.parent==dictation.ACTIVE.parent else "",
                offline=all((components.OFFLINE/p.filename).is_file() for p in components.BUNDLED.values()),
                bundled={k:v.version for k,v in components.BUNDLED.items()},
                winget=(Path(os.getenv("LOCALAPPDATA",""))/"Microsoft/WindowsApps/winget.exe").is_file(),
                tailscale=installed(network.tailscale),speech=dictation.available(),remote=bool(net.url and not net.fingerprint))


class ComponentAction(BaseModel, extra="forbid"):
    action: Literal["recommended","check","tailscale","speech","android","ntfy","codex","claude"]


@admin.post("/api/components")
def component_action(body: ComponentAction):
    if not components.manager.start(body.action):
        raise HTTPException(409,"请等待当前操作完成")
    return components.manager.status()


@admin.get("/api/components")
def component_progress():
    return components.manager.status()


@admin.get("/api/components/qr/{key}")
def component_qr(key: Literal["android","ios","ntfy"]):
    data=io.BytesIO()
    item=components.manager.updates.get(key)
    qrcode.make(item.url if item else components.MOBILE[key],border=3).save(data,format="PNG")
    return Response(data.getvalue(),media_type="image/png")


@phone.get("/api/components/apk/{key}")
def phone_package(key: Literal["android","ntfy"]):
    item=components.manager.apks.get(key)
    path=components.cached(item) if item else None
    if not path:
        raise HTTPException(404)
    return FileResponse(path,filename=item.filename,media_type="application/vnd.android.package-archive")


@admin.get("/api/network")
def state():
    with lock:
        if net.process and net.process.poll() is not None:
            net.url = ""
        return dict(url=net.url, fingerprint=net.fingerprint,
                    code=pin if time.time()<expires and attempts<6 and net.url else "",
                    devices=[dict(id=d["id"], label=d["label"], until=d["until"],
                                  pushEnabled=bool(d.get("push") or d.get("direct"))) for d in devices.values()],
                    expires=expires)


@admin.post("/api/network")
def configure(body: Mode):
    global pin, expires, attempts
    with lock:
        pin = ""
    if body.mode != "renew":
        try:
            net.start(body.mode)
        except (ValueError, KeyError, OSError, subprocess.SubprocessError) as exc:
            raise HTTPException(409, str(exc) if isinstance(exc, ValueError) else "请检查 Tailscale 和端口") from None
    with lock:
        if net.url:
            pin = f"{secrets.randbelow(100000000):08d}"
            expires, attempts = int(time.time()+300), 0
        return state()


@admin.get("/api/qr")
def qr():
    if not net.url:
        raise HTTPException(409)
    data = io.BytesIO()
    qrcode.make(net.url, border=2).save(data, format="PNG")
    return Response(data.getvalue(), media_type="image/png")


@admin.post("/api/revoke/{device}")
def revoke(device: str):
    with lock:
        for k in list(devices):
            if devices[k]["id"] == device:
                del devices[k]
        save()
        return state()


@admin.post("/api/shutdown")
def shutdown():
    if components.manager.status()["busy"]:
        raise HTTPException(409,"请等待当前操作完成")
    if pending or outbox or starts.busy():
        raise HTTPException(409, "请等待正在投递的消息结束")
    server.should_exit = True
    return {"ok": True}


if __name__ == "__main__":
    if getattr(sys, "frozen", False):
        import ctypes
        ctypes.windll.kernel32.SetDllDirectoryW(None)
    if "--prepare-full" in sys.argv:
        components.offline_zip(lambda stage,n,total:print(f"\r{stage} {n//1048576} / {total//1048576} MB",end="",flush=True))
        sys.exit(0)
    if "--self-test" in sys.argv:
        import ssl
        import sqlite3
        assert ssl.create_default_context() and sqlite3.sqlite_version
        assert (WEB/"workspace.js").is_file()
        qrcode.make("test").save(io.BytesIO(),format="PNG")
        network.config(phone,"127.0.0.1",8766).load()
        if getattr(sys,"frozen",False):
            import sherpa_onnx
        if dictation.available():
            dictation.recognizer()
        for asset in localized.SCRIPTS:
            assert localized.script(asset,"en")
        print("Agent Pocket runtime OK")
        sys.exit(0)
    if console.reopen():
        sys.exit(0)
    load()
    base = f"http://127.0.0.1:{network.LOCAL_PORT}"
    server = uvicorn.Server(network.config(admin, "127.0.0.1", network.LOCAL_PORT))
    def launch():
        while not server.started:
            time.sleep(.1)
        if "--remote" in sys.argv or getattr(sys,"frozen",False):
            try:
                configure(Mode(mode="remote"))
            except HTTPException as exc:
                print(exc.detail, flush=True)
        url = base+"/#"+desktop_token
        console.remember(url)
        if not devices:
            url=base+"/?pair#"+desktop_token
        threading.Thread(target=watch, daemon=True).start()
        print("Agent Pocket is running. Close this window to stop.", flush=True)
        if "--headless" not in sys.argv:
            webbrowser.open(url)
    threading.Thread(target=launch, daemon=True).start()
    try:
        server.run()
    finally:
        stop_push.set()
        push_pool.shutdown(wait=False, cancel_futures=True)
        with net.lock:
            net.want_remote=False
            net.stop()
        if server.started:
            console.LINK.unlink(missing_ok=True)
