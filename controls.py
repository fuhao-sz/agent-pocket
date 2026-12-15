"""Turn preferences and lifetime of native Codex goals owned by this bridge."""
from dataclasses import dataclass
import threading
import time

import bridge

CLAUDE_MODELS = ("sonnet","opus","haiku")
CLAUDE_EFFORTS = ["low","medium","high","xhigh","max"]
_cache={}
_lock=threading.Lock()
_goals={}


@dataclass(frozen=True)
class Settings:
    mode: str="default"
    effort: str=""
    files: tuple=()
    model: str=""

    @property
    def custom(self):
        return self.mode!="default" or bool(self.effort or self.model)


def capabilities(cwd):
    key=str(cwd)
    with _lock:
        if key in _cache and _cache[key][0]>time.monotonic():
            return _cache[key][1]
    with bridge.connection(cwd) as rpc:
        config=rpc.call("config/read",{"cwd":key})["config"]
        models=rpc.call("model/list",{})["data"]
        result=dict(model=config.get("model") or next((m["model"] for m in models if m["isDefault"]),""),
                    effort=config.get("model_reasoning_effort"),
                    audio=[m["model"] for m in models if "audio" in m.get("inputModalities",[])],
                    models={m["model"]:[x["reasoningEffort"] for x in m["supportedReasoningEfforts"]] for m in models})
    with _lock:
        _cache[key]=(time.monotonic()+300,result)
    return result


def limits(provider,cwd,model=None,effort=None):
    if provider=="claude":
        return dict(modes=["default","plan"],efforts=CLAUDE_EFFORTS,model=model,effort=None,models={m:CLAUDE_EFFORTS for m in CLAUDE_MODELS})
    data=capabilities(cwd)
    model=model or data["model"]
    return dict(modes=["default","plan","goal"],efforts=data["models"].get(model,[]),
                model=model,models=data["models"],audio=model in data["audio"],effort=effort or data["effort"])


def turn_params(rpc,result,settings):
    params={}
    voice=any(f.audio for f in settings.files)
    chosen=settings.model or result.get("model")
    if settings.effort or voice or settings.model:
        models=rpc.call("model/list",{})["data"]
        if settings.model:
            if not any(m["model"]==chosen for m in models):
                raise ValueError("所选模型不可用，请刷新模型列表")
            params["model"]=chosen
        enabled=next((m["supportedReasoningEfforts"] for m in models if m["model"]==chosen),[])
        if voice and not any(m["model"]==chosen and "audio" in m.get("inputModalities",[]) for m in models):
            raise ValueError("当前模型不能直接接收录音，请切换到听写")
        if settings.effort and settings.effort not in [m["reasoningEffort"] for m in enabled]:
            raise ValueError("当前模型不支持这个推理强度，请刷新后选择其他档位")
        if settings.effort:
            params["effort"]=settings.effort
    if chosen:
        params["collaborationMode"]=dict(mode="plan" if settings.mode=="plan" else "default",
            settings=dict(model=chosen,reasoning_effort=settings.effort or (None if settings.model else result.get("reasoningEffort")),
                          developer_instructions=None))
    return params


def can_pause(sid):
    with _lock:
        return sid in _goals


def request_pause(sid):
    with _lock:
        if sid not in _goals:
            raise ValueError("该目标未由当前手机服务运行，请在原会话管理")
        _goals[sid].set()


def run_goal(rpc,tid,objective,params):
    previous=rpc.call("thread/goal/get",dict(threadId=tid)).get("goal")
    if previous and previous["status"] not in ("complete","paused"):
        raise ValueError("已有未结束的目标，请先在原会话处理或新建会话")
    sid="codex-"+tid
    pause=threading.Event()
    def update(status,**extra):
        return rpc.call("thread/goal/set",dict(threadId=tid,origin="user",status=status,**extra))["goal"]
    # Setting an active goal while idle itself starts work. Stage it paused, then
    # attach it to the one structured user turn carrying tools, files and effort.
    update("paused",objective=objective)
    turn=rpc.call("turn/start",params)["turn"]["id"]
    with _lock:
        _goals[sid]=pause
    active=False
    try:
        goal=update("active")
        active=goal["status"]=="active"
        limit=time.monotonic()+6*3600
        while active:
            if rpc.task.state in ("pausing","stopping"):
                goal=update("paused")
                active=False
                current=rpc.task.turn or turn
                if current not in rpc.finished:
                    rpc.call("turn/interrupt",dict(threadId=tid,turnId=current))
                    deadline=time.monotonic()+30
                    while current not in rpc.finished:
                        rpc.receive(deadline)
                if rpc.task.state=="stopping" or not rpc.task.wait_for_resume():
                    return "目标已暂停"
                goal=update("active")
                active=goal["status"]=="active"
                continue
            if pause.is_set() or time.monotonic()>=limit:
                goal=update("paused")
                active=False
                break
            try:
                msg=rpc.receive(min(limit,time.monotonic()+1),poll=True)
            except TimeoutError:
                continue
            if msg.get("method")=="turn/completed":
                turn=msg["params"]["turn"]["id"]
                goal=rpc.call("thread/goal/get",dict(threadId=tid)).get("goal")
                active=bool(goal and goal["status"]=="active")
                if rpc.finished[turn]!="completed":
                    raise ValueError("目标执行中断，请核对原会话")
            elif msg.get("method")=="turn/started":
                turn=msg["params"]["turn"]["id"]
            elif msg.get("method") in ("thread/goal/updated","thread/goal/cleared") and msg["params"].get("threadId")==tid:
                goal=msg["params"].get("goal")
                active=bool(goal and goal["status"]=="active")
        rpc.finish(rpc.task.turn or turn)
        status=goal.get("status") if goal else None
        return {"complete":"目标已完成","paused":"目标已暂停","blocked":"目标需要处理",
                "usageLimited":"目标已达用量限制","budgetLimited":"目标已达预算"}.get(status,"目标已结束")
    finally:
        with _lock:
            _goals.pop(sid,None)
        if active:
            update("paused")
