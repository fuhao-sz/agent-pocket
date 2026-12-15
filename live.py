"""State for jobs started by this process. Desktop-owned sessions remain read only here."""
from contextlib import contextmanager
import json
import queue
import secrets
import subprocess
import threading
import time

import agents

_lock=threading.RLock()
_tasks={}
_quota={}
CONTINUE="继续完成上一轮被暂停的任务，先检查已完成的步骤，避免重复执行。"


def rate_limits(snapshot):
    if not snapshot:
        return
    values=[]
    for key in ("primary","secondary"):
        window=snapshot.get(key)
        if window and isinstance(window.get("usedPercent"),(float,int)):
            values.append({k:window.get(k) for k in ("usedPercent","windowDurationMins","resetsAt")})
    if values:
        with _lock:
            _quota.update(windows=values,updated=int(time.time()))


def quota():
    with _lock:
        return dict(_quota)


class Task:
    def __init__(self,sid):
        self.sid=sid
        self.id=secrets.token_hex(12)
        self.state="running"
        self.wake=threading.Event()
        self.item=None
        self.text=""
        self.tokens=None
        self.start=int(time.time())
        self.turn=None

    def delta(self,item,text):
        with _lock:
            if self.item!=item:
                self.item=item
                self.text=""
            self.text=(self.text+text)[:12000]

    def observe(self,msg):
        method=msg.get("method")
        p=msg.get("params") or {}
        if p.get("threadId")!=self.sid[6:]:
            return
        if method=="turn/started":
            self.turn=p["turn"]["id"]
        elif method=="item/agentMessage/delta":
            self.delta(p.get("itemId"),p["delta"])
        elif method=="thread/tokenUsage/updated":
            self.tokens=p["tokenUsage"]["total"].get("totalTokens")

    def wait_for_resume(self):
        with _lock:
            if self.state=="stopping":
                return False
            self.wake.clear()
            self.state="paused"
        self.wake.wait(6*3600)
        with _lock:
            if self.state!="resuming":
                return False
            self.state="running"
            self.text=""
            return True


@contextmanager
def owned(sid):
    task=Task(sid)
    with _lock:
        if sid in _tasks:
            raise ValueError("会话已有后台任务")
        _tasks[sid]=task
    try:
        yield task
    finally:
        with _lock:
            _tasks.pop(sid,None)


def command(sid,job,action):
    with _lock:
        task=_tasks.get(sid)
        if not task or task.id!=job:
            raise ValueError("本轮任务已结束，请刷新")
        allowed={"pause":["running"],"resume":["paused"],"stop":["running","paused","pausing"]}
        if task.state not in allowed.get(action,[]):
            raise ValueError("任务状态已变化，请刷新")
        task.state={"pause":"pausing","resume":"resuming","stop":"stopping"}[action]
        task.wake.set()
        return task.state


def snapshot(sid,full=True):
    with _lock:
        task=_tasks.get(sid)
        if not task:
            return None
        result=dict(job=task.id,state=task.state,start=task.start,tokens=task.tokens)
        if full:
            result["text"]=agents.clean(task.text)
        return result


def run_turn(rpc,task,params):
    while True:
        turn=rpc.call("turn/start",params)["turn"]["id"]
        deadline=time.monotonic()+6*3600
        interrupted=False
        while turn not in rpc.finished:
            if task.state in ("pausing","stopping") and not interrupted:
                rpc.call("turn/interrupt",dict(threadId=params["threadId"],turnId=turn))
                interrupted=True
            if time.monotonic()>=deadline:
                raise ValueError("等待本轮完成超时")
            try:
                rpc.receive(min(deadline,time.monotonic()+.25),poll=True)
            except TimeoutError:
                continue
        if rpc.finished[turn]!="interrupted" or not interrupted:
            return rpc.finish(turn)
        if task.state=="stopping" or not task.wait_for_resume():
            return "任务已停止"
        params=dict(params,input=[dict(type="text",text=CONTINUE,text_elements=[])])


def run_claude(exe,row,options,message):
    """Only stream model text. Tool arguments and thinking never enter the live feed."""
    sid=row["id"][7:]
    new=row.get("new",False)
    with owned(row["id"]) as task:
        while True:
            args=[exe,"-p","--session-id" if new else "--resume",sid,*options,
                  "--output-format","stream-json","--verbose","--include-partial-messages"]
            with subprocess.Popen(args,cwd=row["cwd"],stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                                  stderr=subprocess.DEVNULL,creationflags=agents.HIDDEN) as proc:
                lines=queue.Queue()
                def read(stream,events):
                    try:
                        for line in stream:
                            events.put(line)
                    finally:
                        events.put(None)
                threading.Thread(target=read,args=(proc.stdout,lines),daemon=True).start()
                result=None
                try:
                    proc.stdin.write(message.encode("utf-8"))
                    proc.stdin.close()
                    deadline=time.monotonic()+1800
                    while True:
                        if task.state in ("pausing","stopping") and proc.poll() is None:
                            proc.terminate()
                            break
                        if time.monotonic()>=deadline:
                            raise ValueError("Claude 响应超时，请核对会话")
                        try:
                            line=lines.get(timeout=.25)
                        except queue.Empty:
                            continue
                        if line is None:
                            break
                        record=json.loads(line)
                        if record.get("type")=="result":
                            result=record
                        event=record.get("event") or {}
                        delta=event.get("delta") or {}
                        if delta.get("type")=="text_delta":
                            task.delta("reply",delta["text"])
                    proc.wait(timeout=8)
                finally:
                    if proc.poll() is None:
                        proc.kill()
                if task.state=="stopping":
                    return "任务已停止"
                if result and not result.get("is_error") and proc.returncode==0:
                    return "Claude 已完成本轮"
                if task.state!="pausing":
                    raise ValueError("Claude 执行失败，请检查电脑上的登录和权限")
            if not task.wait_for_resume():
                return "任务已停止"
            new=False
            message=CONTINUE
