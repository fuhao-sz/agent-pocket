"""Headless Codex app-server. Each job owns its stdio connection until turn/completed."""
from collections import OrderedDict
from contextlib import contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import queue
import sqlite3
import subprocess
import threading
import time
from uuid import uuid4

import agents
import desktop
import paths
import uploads
import live


def opaque(value):
    return sha256(str(value).encode()).hexdigest()[:24]


def folder(value):
    if not value:
        return None
    path = Path(os.path.normpath(value))
    if os.name == "nt" and str(path).startswith("\\\\?\\"):
        path = Path(str(path)[4:])
    if not path.is_absolute() or path == Path(path.anchor) or str(path).startswith("\\\\"):
        return None
    try:
        path = path.resolve(strict=True)
        if path.is_dir() and not str(path).startswith("\\\\") and path != Path.home():
            return path
    except (OSError, RuntimeError, ValueError):
        pass
    return None


def projects():
    """Only locations registered on the desktop. Never accept a phone-supplied cwd."""
    choices = OrderedDict()
    def add(name, raw):
        path = folder(raw)
        if path:
            key = opaque(os.path.normcase(str(path)))
            choices.setdefault(key, dict(id=key, name=name or path.name, path=str(path)))
    try:
        with agents.connect("state_5.sqlite") as db:
            for name, path in db.execute("""SELECT p.name, r.path FROM project_roots r
                    JOIN projects p ON p.id=r.project_id ORDER BY p.position,r.position"""):
                add(name, path)
    except sqlite3.Error:
        pass
    for path in extra_roots():
        add("", path)
    return choices


def extra_roots():
    file = desktop.DATA/"folders.json"
    if not file.exists():
        return []
    return json.loads(file.read_text("utf-8"))


def register_folder(value, remove=False):
    paths = extra_roots()
    if remove:
        paths = [p for p in paths if p != value]
    else:
        path = folder(value)
        if not path:
            raise ValueError("请选择现有的本地项目文件夹")
        if str(path) not in paths:
            paths.append(str(path))
    desktop.DATA.mkdir(parents=True, exist_ok=True)
    tmp = desktop.DATA/"folders.tmp"
    tmp.write_text(json.dumps(paths, ensure_ascii=False), "utf-8")
    tmp.replace(desktop.DATA/"folders.json")
    return paths


class WriterBusy(ValueError):
    """The existing owner must consume input. No turn has been submitted."""


def check_rpc_error(method, params, error):
    message=str(error.get("message","")).lower()
    if method=="thread/resume":
        sid=params["threadId"]
        if error.get("code")==-32600 and message.strip(". ")==f"thread {sid} already has an active writer":
            raise WriterBusy("此会话由另一个 Codex 进程管理")
        if "not found" in message or "no rollout" in message:
            raise ValueError("找不到原会话记录，消息未发送，请刷新会话列表")
        raise ValueError(f"原会话恢复失败（{error.get('code')}），消息未发送")
    if method=="thread/queue/add":
        raise ValueError("Codex 没有确认入队，请先检查原会话队列，避免重复发送")
    raise ValueError(f"Codex 未能执行 {method}（{error.get('code')}）")


class Rpc:
    def __init__(self, cwd):
        env = {k:v for k,v in os.environ.items() if not k.startswith("CODEX_") or k=="CODEX_HOME"}
        self.process = subprocess.Popen([agents.codex_exe(), "app-server", "--stdio"], cwd=cwd,
            env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            creationflags=agents.HIDDEN)
        self.messages = queue.Queue()
        self.task=None
        self.seq = 0
        self.finished = {}
        threading.Thread(target=self.read, daemon=True).start()

    def read(self):
        try:
            for line in self.process.stdout:
                self.messages.put(json.loads(line))
        finally:
            self.messages.put(None)

    def write(self, **data):
        self.process.stdin.write(json.dumps(data, ensure_ascii=False).encode()+b"\n")
        self.process.stdin.flush()

    def receive(self, deadline, poll=False):
        try:
            msg = self.messages.get(timeout=max(0,deadline-time.monotonic()))
        except queue.Empty:
            if poll:
                raise TimeoutError from None
            raise ValueError("Codex 响应超时，请先核对会话，勿重复投递") from None
        if msg is None:
            raise ValueError("Codex 后台连接中断，请检查电脑上的会话")
        if "method" in msg and "id" in msg:
            # A background client cannot grant interactive approvals.
            self.write(id=msg["id"],error={"code":-32601, "message":"Interactive action unavailable"})
        if self.task:
            self.task.observe(msg)
        if msg.get("method")=="account/rateLimits/updated":
            live.rate_limits(msg.get("params",{}).get("rateLimits"))
        if msg.get("method") == "turn/completed":
            turn = msg["params"]["turn"]
            self.finished[turn["id"]] = turn["status"]
        return msg

    def call(self, method, params, timeout=30):
        self.seq += 1
        self.write(id=self.seq, method=method, params=params)
        deadline = time.monotonic()+timeout
        while True:
            msg = self.receive(deadline)
            if "method" in msg or msg.get("id") != self.seq:
                continue
            if "error" in msg:
                check_rpc_error(method, params, msg["error"])
            return msg["result"]

    def finish(self, turn):
        deadline = time.monotonic()+6*3600
        while turn not in self.finished:
            self.receive(deadline)
        if self.finished[turn] != "completed":
            raise ValueError("Codex 本轮未完成，请查看会话状态")
        return "Codex 已在后台完成本轮"

    def close(self):
        try:
            self.process.stdin.close()
            self.process.wait(timeout=2)
        except (OSError, subprocess.TimeoutExpired):
            self.process.terminate()
            self.process.wait(timeout=5)


@contextmanager
def connection(cwd):
    rpc = Rpc(cwd)
    try:
        rpc.call("initialize",{"clientInfo":{"name":"agent_pocket","version":paths.VERSION},
                              "capabilities":{"experimentalApi":True}})
        rpc.write(method="initialized", params={})
        yield rpc
    finally:
        rpc.close()


def codex_tools(rpc, cwd):
    params = {"cwds":[str(cwd)]}
    skills = rpc.call("skills/list", params)["data"]
    plugins = rpc.call("plugin/installed", params)["marketplaces"]
    options = {}
    for group in skills:
        for skill in group["skills"]:
            if skill["enabled"]:
                path = skill["path"]
                options[opaque("skill:"+path)] = dict(kind="skill",name=skill["name"],path=path,
                    label=(skill.get("interface") or {}).get("displayName") or skill["name"])
    for market in plugins:
        for p in market["plugins"]:
            if p["installed"] and p["enabled"] and p.get("availability") != "DISABLED_BY_ADMIN":
                path = "plugin://"+p["id"]
                options[opaque(path)] = dict(kind="plugin",name=p["name"],path=path,
                    label=(p.get("interface") or {}).get("displayName") or p["name"])
    return options


def claude_tools(cwd):
    options = {}
    for root in (agents.CLAUDE/"skills", Path(cwd)/".claude/skills"):
        for file in root.glob("*/SKILL.md"):
            name = file.parent.name
            options[opaque("claude:"+name)] = dict(name=name,label=name,kind="skill",path=str(file))
    settings = {}
    for file in [agents.CLAUDE/"settings.json",Path(cwd)/".claude/settings.json",
                 Path(cwd)/".claude/settings.local.json"]:
        if file.is_file():
            settings.update(json.loads(file.read_text("utf-8-sig")).get("enabledPlugins",{}))
    installed = agents.CLAUDE/"plugins/installed_plugins.json"
    if installed.exists():
        plugins = json.loads(installed.read_text("utf-8-sig")).get("plugins",{})
        for key, versions in plugins.items():
            if not settings.get(key) or not isinstance(versions,list):
                continue
            if any(not v.get("projectPath") or Path(v["projectPath"])==Path(cwd) for v in versions):
                options[opaque("claude-plugin:"+key)] = dict(name=key.split("@")[0],label=key,
                    kind="plugin",path=key)
    return options


def options(provider,cwd):
    if provider=="claude":
        return claude_tools(cwd)
    with connection(cwd) as rpc:
        return codex_tools(rpc,cwd)


def resolve(keys, available):
    if any(k not in available for k in keys):
        raise ValueError("技能或插件已变化，请重新选择")
    return [available[k] for k in dict.fromkeys(keys)]


def prompt(text, tools, provider):
    prefix = []
    for item in tools:
        if provider == "claude":
            prefix.append(("/" if item["kind"]=="skill" else "插件 ")+item["name"])
        elif item["kind"]=="skill":
            prefix.append("$"+item["name"])
        else:
            prefix.append("[@"+item["name"]+"]("+item["path"]+")")
    if not prefix:
        return text
    return "请使用 "+"、".join(prefix)+" 完成以下请求。\n"+text


def inputs(text, tools, files=()):
    text=uploads.describe(text,files)
    parts = [{"type":"text","text":prompt(text,tools,"codex"),"text_elements":[]}]
    for item in tools:
        parts.append(dict(type="skill" if item["kind"]=="skill" else "mention",
                          name=item["name"],path=item["path"]))
    parts.extend(dict(type="localImage",path=str(f.path)) for f in files if f.image)
    parts.extend(dict(type="localAudio",path=str(f.path)) for f in files if f.audio)
    return parts


def enqueue_owned(rpc, sid, content):
    # Only reached after an explicit pre-turn writer conflict. No replay on timeout.
    client_id=str(uuid4())
    result=rpc.call("thread/queue/add",dict(threadId=sid,input=content,clientUserMessageId=client_id))
    item=result.get("queuedSubmission") or {}
    if not item.get("id") or item.get("clientUserMessageId")!=client_id:
        raise ValueError("未确认入队结果，请先核对原会话队列")
    return "已加入原会话队列，等待桌面端处理，请勿重复发送"


def run_codex(cwd, sid, text, keys, started, settings=None, *, fork=False):
    import controls
    settings=settings or controls.Settings()
    with connection(cwd) as rpc:
        tools=resolve(keys,codex_tools(rpc,cwd)) if keys else []
        if fork:
            result=rpc.call("thread/fork",dict(threadId=sid,cwd=str(cwd),ephemeral=False,
                deferGoalContinuation=True,excludeTurns=True,sandbox="workspace-write",approvalPolicy="never"))
        elif sid:
            try:
                result=rpc.call("thread/resume",{"threadId":sid,"excludeTurns":True})
            except WriterBusy:
                if settings.custom:
                    raise
                return enqueue_owned(rpc,sid,inputs(text,tools,settings.files))
        else:
            result=rpc.call("thread/start",{"cwd":str(cwd),"ephemeral":False,
                                            "sandbox":"workspace-write","approvalPolicy":"never"})
        tid = result["thread"]["id"]
        if not agents.uid(tid) or (sid and (tid==sid)==fork):
            raise ValueError("后台会话标识不匹配，已停止发送")
        if fork:
            if folder(result.get("cwd"))!=folder(cwd):
                raise ValueError("分支目录与原项目不符，已停止投递")
            if rpc.call("thread/goal/get",dict(threadId=tid)).get("goal"):
                rpc.call("thread/goal/clear",dict(threadId=tid,origin="user"))
        params=controls.turn_params(rpc,result,settings)
        params.update(threadId=tid,input=inputs(text,tools,settings.files))
        with live.owned("codex-"+tid) as task:
            rpc.task=task
            started(task.sid)
            if settings.mode=="goal":
                return controls.run_goal(rpc,tid,text,params)
            return live.run_turn(rpc,task,params)
