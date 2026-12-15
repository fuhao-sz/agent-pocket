"""Coordinate new threads before their first persisted turn appears in the local indexes."""
from collections import OrderedDict
import threading
import time
from pathlib import Path
from uuid import uuid4

import agents
import bridge


class Starts:
    def __init__(self):
        self.lock=threading.RLock()
        self.jobs=OrderedDict()

    def submit(self, key, project, provider, text, tools, settings=None):
        with self.lock:
            fingerprint=(project["id"],provider,text,tuple(tools),settings)
            if key in self.jobs:
                if self.jobs[key]["fingerprint"]!=fingerprint:
                    raise ValueError("请求编号已用于其他任务")
                return
            if sum(j["active"] for j in self.jobs.values())>=4:
                raise ValueError("同时创建的会话过多，请稍后再试")
            job=dict(fingerprint=fingerprint,active=True,state="starting",sid=None,
                     created=int(time.time()),info="正在连接后台",cwd=project["path"])
            self.jobs[key]=job
            if len(self.jobs)>200:
                oldest=next(k for k,v in self.jobs.items() if not v["active"])
                del self.jobs[oldest]
            threading.Thread(target=self.execute,args=(job,),daemon=True).start()

    def execute(self,job):
        _,provider,text,tools,settings=job["fingerprint"]
        def started(sid):
            with self.lock:
                job.update(sid=sid,state="running",info="正在后台处理")
        def notify(info):
            with self.lock:
                job["info"]=info
        try:
            if provider=="codex":
                result=bridge.run_codex(job["cwd"],None,text,tools,started,settings)
            else:
                sid="claude-"+str(uuid4())
                started(sid)
                result=agents.send(dict(id=sid,cwd=job["cwd"],new=True),text,notify,tools,settings)
            end="done"
        except Exception as exc:
            result=str(exc) if type(exc) is ValueError else "创建或执行失败，请检查电脑上的 CLI 和登录状态"
            end="failed"
        with self.lock:
            job.update(active=False,state=end,info=result,ended=int(time.time()))

    def state(self,key):
        with self.lock:
            job=self.jobs.get(key)
            if not job:
                return None
            return {k:job[k] for k in ("sid","state","info")}

    def busy(self,sid=None):
        with self.lock:
            return any(j["active"] and (not sid or j["sid"]==sid) for j in self.jobs.values())

    def merged(self,cache):
        result=dict(cache)
        with self.lock:
            for j in self.jobs.values():
                sid=j["sid"]
                if not sid or (not j["active"] and time.time()-j["ended"]>3600):
                    continue
                _,provider,text,_,_=j["fingerprint"]
                if sid in result and result[sid].get("events"):
                    if j["state"]=="failed" and result[sid]["updated"]<=j.get("ended",0):
                        result[sid]=dict(result[sid],preview=j["info"],status="failed")
                    continue
                result[sid]=dict(id=sid, agent="Codex" if provider=="codex" else "Claude Code",
                    project=Path(j["cwd"]).name, cwd=j["cwd"], queue=0, title=agents.clean(text)[:90],
                    status=j["state"], start=j["created"],end=j.get("ended",0),updated=j.get("ended",j["created"]),
                    preview=j["info"],events=[agents.event("user",text,j["created"]*1000),
                                             agents.event("tool",j["info"],j.get("ended",j["created"])*1000)])
        return result
