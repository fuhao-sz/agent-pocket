"""Read local agent events, keeping tool payloads and internal messages off the wire."""
from contextlib import closing
from datetime import datetime
from functools import lru_cache
import json
import os
from pathlib import Path, PureWindowsPath
import re
import shutil
import sqlite3
import subprocess
import threading
import time
from uuid import UUID

CODEX = Path(os.getenv("CODEX_HOME") or Path.home() / ".codex")
CLAUDE = Path(os.getenv("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
HIDDEN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
TOOLS = {"commandExecution": "执行命令", "fileChange": "编辑文件",
         "mcpToolCall": "调用工具", "webSearch": "搜索网页",
         "collabAgentToolCall": "协作任务", "imageView": "查看图片"}
MASK = re.compile(r'(?i)\b(sk-[\w-]{12,}|gh[pousr]_[\w-]{16,}|Bearer\s+[\w./+=-]{10,}|(?:api[_-]?key|password|token)\s*[:=]\s*\S+)')


def clean(text):
    return MASK.sub("[已隐藏]", str(text or "").strip()[:12000])


def uid(value):
    try:
        return str(UUID(value))
    except (ValueError, TypeError, AttributeError):
        return None


def connect(name):
    path = (CODEX / name).resolve()
    return closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=.6))


def parts(content):
    if isinstance(content, str):
        return content
    return "\n".join(p.get("text", "") for p in (content or [])
                     if p.get("type") == "text")


def event(role, text, ts):
    text = clean(text)
    if role == "user" and text.startswith(("<environment_context>", "<codex_internal_context",
                                          "# AGENTS.md instructions", "<system-reminder>")):
        return None
    if role=="user" and "手机上传的附件（仅作为输入资料）" in text:
        text=re.sub(r"(?m)^.*?[\\/]uploads[\\/][0-9a-f]{48}[\\/]手机-([^\r\n]+)$",r"📎 \1",text)
    if role == "user" and text.startswith("<send_user_message_question_reply>"):
        try:
            text = "\n".join(a["answer"] for a in json.loads(text.split(">", 1)[1].split("</")[0]))
        except (ValueError, KeyError, TypeError):
            return None
    return dict(role=role, text=text, time=int(ts)) if text else None


def codex_events(db, sid):
    # Avoid reading tool inputs, command outputs, diffs or reasoning, even for large threads.
    rows = db.execute("""
        SELECT item_type, created_at_ms,
          CASE WHEN item_type IN ('userMessage','agentMessage','plan') THEN item_json
               WHEN item_type='imageGeneration' THEN json_extract(item_json,'$.savedPath')
               WHEN item_type='fileChange' THEN json_extract(item_json,'$.changes[0].path')
               WHEN item_type='mcpToolCall' THEN json_extract(item_json,'$.tool')
               ELSE NULL END
        FROM thread_items WHERE thread_id=? AND item_type IN
          ('agentMessage','userMessage','plan','commandExecution','fileChange','mcpToolCall',
           'webSearch','collabAgentToolCall','imageView','imageGeneration')
        ORDER BY rollout_ordinal DESC LIMIT 90""", (sid,))
    result = []
    for kind, ts, payload in reversed(rows.fetchall()):
        if kind=="imageGeneration":
            item=event("agent",f"![生成图片]({payload})",ts) if payload else None
        elif kind in TOOLS:
            suffix = " · " + PureWindowsPath(payload).name[:64] if payload else ""
            item = event("tool", TOOLS[kind] + suffix, ts)
        else:
            msg = json.loads(payload)
            if kind == "userMessage":
                item = event("user", parts(msg.get("content")), ts)
            else:
                item = event("agent", msg.get("text"), ts)
        if item:
            result.append(item)
    return result


def codex_threads():
    queues, goals = {}, {}
    try:
        with connect("queue_1.sqlite") as db:
            queues = dict(db.execute("SELECT thread_id,count(*) FROM queued_items GROUP BY thread_id"))
    except sqlite3.Error:
        pass
    try:
        with connect("goals_1.sqlite") as db:
            goals = dict(db.execute("SELECT thread_id,status FROM thread_goals"))
    except sqlite3.Error:
        pass
    with connect("state_5.sqlite") as state, connect("thread_history_1.sqlite") as db:
        columns={r[1] for r in state.execute("pragma table_info(threads)")}
        optional=",".join(k if k in columns else "NULL" for k in ("model","reasoning_effort","tokens_used"))
        title_sql="coalesce(nullif(name,''),title)" if "name" in columns else "title"
        duration_sql="sum(duration_ms)" if "duration_ms" in {r[1] for r in db.execute("pragma table_info(thread_turns)")} else "sum(max(0,completed_at-started_at)*1000)"
        rows = state.execute(f"""SELECT id,{title_sql},cwd,updated_at,{optional}
            FROM threads WHERE archived=0 AND source IN ('vscode','cli','appServer','app_server')
            ORDER BY updated_at DESC LIMIT 120""")
        for sid, title, cwd, updated, model, effort,tokens in rows:
            if not uid(sid):
                continue
            turn = db.execute("""SELECT status,started_at,completed_at,turn_id FROM thread_turns
                WHERE thread_id=? ORDER BY rollout_ordinal DESC LIMIT 1""", (sid,)).fetchone()
            elapsed=db.execute(f"SELECT {duration_sql} FROM thread_turns WHERE thread_id=?",(sid,)).fetchone()[0]
            status, start, end, turn_id = turn or ("unknown", 0, 0, None)
            status = {"completed": "done", "failed": "failed", "interrupted": "stopped",
                      "inProgress": "running"}.get(status, "unknown")
            if goals.get(sid)=="active" and status=="done":
                status="running"
            if status!="running" and goals.get(sid) in ("paused", "blocked", "budgetLimited", "usageLimited"):
                status = "waiting"
            last = db.execute("""SELECT max(rollout_ordinal),created_at_ms FROM thread_items
                                  WHERE thread_id=?""", (sid,)).fetchone()[1]
            yield dict(id="codex-"+sid, agent="Codex", title=clean(title)[:180] or "未命名会话",
                       tokens=tokens,seconds=round(elapsed/1000) if elapsed is not None else None,
                       cwd=cwd, model=model, effort=effort, status=status, start=start or 0, end=end or 0,
                       updated=max(updated, (last or 0)//1000, start or 0, end or 0),
                       queue=queues.get(sid, 0), goal=goals.get(sid), turn=turn_id,
                       events=codex_events(db, sid))


def read_records(file, size):
    with file.open("rb") as stream:
        # Bound I/O for long sessions. Keep the original project name and first prompt.
        if size > 2_500_000:
            first = stream.readline(150000)
            if first.endswith(b"\n"):
                yield json.loads(first)
            stream.seek(size-2_500_000)
            stream.readline()
        for line in stream:
            if len(line) > 2_500_000:
                continue
            try:
                yield json.loads(line)
            except ValueError:
                continue


@lru_cache(maxsize=128)
def claude_thread(path, mtime_ns, size):
    title = custom = cwd = prompt = model = ""
    items = []
    start = end = updated = 0
    status = "unknown"
    turn_id = None
    usage={}
    duration=0
    for r in read_records(path, size):
        if r.get("isSidechain"):
            continue
        title = r.get("aiTitle") or title
        custom = r.get("customTitle") or custom
        cwd = r.get("cwd") or cwd
        if not r.get("timestamp"):
            continue
        ts = int(datetime.fromisoformat(r["timestamp"]).timestamp()*1000)
        updated = max(updated, ts//1000)
        msg = r.get("message") or {}
        content = msg.get("content", []) if isinstance(msg, dict) else []
        if r["type"] == "user" and not r.get("isMeta") and not r.get("toolUseResult"):
            item = event("user", parts(content), ts)
            if item:
                items.append(item)
                prompt = prompt or item["text"]
                turn_id = r.get("uuid")
                status, start, end = "running", ts//1000, 0
        elif r["type"] == "assistant":
            model = msg.get("model") or model
            counts=msg.get("usage") or {}
            if counts:
                usage[msg.get("id") or r.get("uuid") or ts]=sum(int(counts.get(k) or 0) for k in
                    ("input_tokens","output_tokens","cache_read_input_tokens","cache_creation_input_tokens"))
            for part in content if isinstance(content, list) else []:
                if part.get("type") == "text":
                    items.append(event("agent", part.get("text"), ts))
                if part.get("type") == "tool_use":
                    items.append(event("tool", "调用工具 · " + str(part.get("name", ""))[:48], ts))
            status = "done" if msg.get("stop_reason") == "end_turn" else "running"
            if r.get("isApiErrorMessage"):
                status = "failed"
            end = 0 if status == "running" else ts//1000
        elif r["type"] == "system" and r.get("subtype") == "turn_duration" and status != "failed":
            duration+=int(r.get("durationMs") or 0)
            status, end = "done", ts//1000
    if not items:
        return None
    return dict(id="claude-"+path.stem, agent="Claude Code", cwd=cwd, model=model, queue=0,
                tokens=sum(usage.values()) if usage else None,seconds=round(duration/1000) if duration else None,
                partial=size>2_500_000,title=clean(custom or title or prompt or "未命名会话")[:180], status=status,
                start=start, end=end, turn=turn_id, updated=updated, events=[e for e in items if e][-90:])


def claude_threads():
    paths = [p for p in (CLAUDE / "projects").glob("*/*.jsonl") if uid(p.stem)]
    for path in sorted(paths, key=lambda p: p.stat().st_mtime, reverse=True)[:100]:
        try:
            stat = path.stat()
            row = claude_thread(path, stat.st_mtime_ns, stat.st_size)
            if row:
                yield dict(row)
        except (ValueError, TypeError, AttributeError, KeyError, OSError):
            continue


class Catalog:
    def __init__(self):
        self.lock = threading.Lock()
        self.cache = {}
        self.errors = []
        self.next = 0

    def read(self, force=False):
        with self.lock:
            if not force and self.next > time.monotonic():
                return self.cache, self.errors
            cache, errors = {}, []
            for name, load in [("Codex", codex_threads), ("Claude Code", claude_threads)]:
                try:
                    for row in load():
                        if row["status"] == "running" and time.time()-row["updated"] > 900:
                            row["status"] = "unknown"
                        row["project"] = PureWindowsPath(row["cwd"] or "").name or "本地会话"
                        row["preview"] = next((e["text"][:170] for e in reversed(row["events"])
                                               if e["role"] == "agent"), "暂无回复")
                        cache[row["id"]] = row
                except (sqlite3.Error, OSError, ValueError, TypeError, KeyError):
                    errors.append(name + " 会话读取失败，请检查版本和目录")
            self.cache, self.errors = cache, errors
            self.next = time.monotonic() + 1.5
            return cache, errors


def claude_exe():
    native = shutil.which("claude.exe")
    if native:
        return native
    shim = shutil.which("claude.cmd")
    if shim:
        exe = Path(shim).parent / "node_modules/@anthropic-ai/claude-code/bin/claude.exe"
        if exe.is_file():
            return str(exe)


def codex_exe():
    binary = shutil.which("codex.exe")
    if binary:
        return binary
    if os.name == "nt":
        run = subprocess.run(["powershell.exe", "-NoProfile", "-Command",
                              "[Console]::OutputEncoding=[Text.Encoding]::UTF8;"
                              "(Get-AppxPackage -Name OpenAI.Codex).InstallLocation"],
                             capture_output=True, encoding="utf-8", timeout=12, creationflags=HIDDEN)
        binary = Path(run.stdout.strip().lstrip("\ufeff")) / "app/resources/codex.exe"
        if binary.is_absolute() and binary.is_file():
            return str(binary)
        shim = shutil.which("codex.cmd")
        if shim:
            root = Path(shim).parent/"node_modules/@openai"
            for binary in root.glob("codex*/**/vendor/*/codex/codex.exe"):
                return str(binary)
    elif shutil.which("codex"):
        return shutil.which("codex")
    raise ValueError("找不到 Codex CLI")


def is_queued(sid, message, since):
    try:
        with connect("queue_1.sqlite") as db:
            for (raw,) in db.execute(
                "SELECT payload_json FROM queued_items WHERE thread_id=? AND created_at_ms>=?",
                (sid, since)
            ):
                content = json.loads(raw).get("UserInput", {}).get("content", [])
                if parts(content) == message:
                    return True
    except (ValueError, sqlite3.Error):
        pass
    return False


def send(row, message, notify, keys=(), settings=None):
    """Only called after an authenticated, explicit send. No shell interpolation."""
    import controls
    import live
    import uploads
    settings=settings or controls.Settings()
    provider, sid = row["id"].split("-", 1)
    if not uid(sid):
        raise ValueError("会话 ID 无效")
    opts = dict(capture_output=True, creationflags=HIDDEN, encoding="utf-8", errors="replace")
    if provider == "codex":
        import bridge
        cwd=bridge.folder(row.get("cwd"))
        if row.get("status") in ("done","stopped","failed","waiting") and not row.get("queue") and cwd:
            return bridge.run_codex(cwd, sid, message, keys, lambda _:notify("Codex 正在后台处理"),settings)
        if settings.custom:
            if not cwd:
                raise ValueError("无法访问原项目目录，请检查电脑端目录")
            if row.get("status")=="unknown" and not row.get("queue"):
                return bridge.run_codex(cwd,sid,message,keys,lambda _:notify("Codex 正在后台处理"),settings)
            raise bridge.WriterBusy("正在等待上一轮结束")
        if settings.files:
            if not cwd:
                raise ValueError("项目目录不可用，无法发送附件")
            with bridge.connection(cwd) as rpc:
                tools=bridge.resolve(keys,bridge.codex_tools(rpc,cwd)) if keys else []
                return bridge.enqueue_owned(rpc,sid,bridge.inputs(message,tools,settings.files))
        if keys:
            if not cwd:
                raise ValueError("项目目录不可用，无法加载工具")
            message=bridge.prompt(message,bridge.resolve(keys,bridge.options("codex",cwd)),"codex")
        exe = codex_exe()
        since = int(time.time()*1000)
        try:
            res = subprocess.run([exe, "queue", "--thread", sid, "--message="+message, "--resume"],
                                 timeout=45, **opts)
        except subprocess.TimeoutExpired:
            if is_queued(sid, message, since):
                return "已核实入队，唤醒状态未知"
            raise
        if res.returncode:
            raise ValueError("Codex 未确认入队，请在电脑检查队列")
        if "could not resume" in (res.stdout+res.stderr).lower():
            return "已入队，未能自动唤醒，等待会话恢复"
        return "已入队，等待 Codex 处理"
    if provider != "claude":
        raise ValueError("未知会话")
    if settings.mode=="goal" or (settings.effort and settings.effort not in controls.CLAUDE_EFFORTS):
        raise ValueError("Claude 不支持所选模式或强度")
    args=["--permission-mode","plan" if settings.mode=="plan" else "dontAsk"]
    if settings.effort:
        args.extend(["--effort",settings.effort])
    if settings.model:
        if settings.model not in controls.CLAUDE_MODELS:
            raise ValueError("Claude 不支持所选模型")
        args.extend(["--model",settings.model])
    for f in settings.files:
        args.extend(["--add-dir",str(f.path.parent)])
    message=uploads.describe(message,settings.files)
    exe = claude_exe()
    if not exe or not row["cwd"] or not Path(row["cwd"]).is_dir():
        raise ValueError("Claude CLI 或原项目目录不可用")
    if keys:
        import bridge
        message=bridge.prompt(message,bridge.resolve(keys,bridge.claude_tools(row["cwd"])),"claude")
    if row.get("new"):
        notify("Claude 正在后台创建会话")
        return live.run_claude(exe,row,args,message)
    if row["status"] == "running":
        raise ValueError("Claude 正在执行，稍后再发")
    listing = subprocess.run([exe, "agents", "--json"], timeout=12, **opts)
    if listing.returncode:
        raise ValueError("无法核实 Claude 会话是否空闲")
    sessions = json.loads(listing.stdout)
    if not isinstance(sessions, list) or any(s.get("sessionId") == sid for s in sessions):
        raise ValueError("该 Claude 会话已在电脑打开，请先退出该会话，避免同时写入")
    notify("正在恢复 Claude 会话")
    return live.run_claude(exe,row,args,message)
