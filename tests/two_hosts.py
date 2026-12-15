"""Launch two isolated loopback-only fixtures. No agents are invoked."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from uuid import uuid4

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
if len(sys.argv)==1:
    import dictation
    os.environ["POCKET_WAV"]=str(dictation.MODEL/"test_wavs/0.wav")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        procs=[]
        try:
            for port in (18351,18352):
                procs.append(subprocess.Popen([sys.executable,"-B",__file__,str(port),tmp]))
            import urllib.request
            for port in (18351,18352):
                for attempt in range(80):
                    try:
                        with urllib.request.urlopen(f"http://127.0.0.1:{port}/",timeout=1):
                            break
                    except OSError:
                        time.sleep(.25)
                else:
                    raise RuntimeError("Fixture failed to start")
            subprocess.run(["node",str(ROOT/"tests/two_hosts.cjs")],check=True)
            a=Path(tmp)/"18351"/"received.txt"
            b=Path(tmp)/"18352"/"received.txt"
            assert not a.exists() and "NEW" in b.read_text() and "FOLLOW" in b.read_text()
            print("Only second host received messages")
        finally:
            for p in procs:
                p.terminate()
                p.wait()
    sys.exit()

port=int(sys.argv[1])
root=Path(sys.argv[2]).resolve()/str(port)
root.mkdir()
os.environ["POCKET_DATA"]=str(root)
import app
import live
import controls
controls.limits=lambda *a:dict(modes=["default","plan","goal"],efforts=["medium","high","xhigh"],effort="medium",audio=True,model="test-small",models={"test-small":["medium","high","xhigh"],"test-large":["high","max"]})
import bridge
import peers
import agents
import uvicorn
from PIL import Image

name="工作站" if port==18351 else "笔记本"
app.socket.gethostname=lambda:name
app.net.url=f"http://127.0.0.1:{port}"
app.pin=str(port)+"555"
app.expires=time.time()+180
peers.discover=lambda **kw:{"second.example.ts.net":{"name":"笔记本","online":True,"host":"second.example.ts.net"}}
peers.origin=lambda host:"http://127.0.0.1:18352"
bridge.projects=lambda:{"abc":{"name":"演示项目","id":"abc","path":str(root)}}
bridge.options=lambda *a:{"test":{"name":"imagegen","kind":"skill","label":"图片创作"},
                          "test2":{"name":"github","kind":"plugin","label":"GitHub"}}
Image.new("RGB",(160,90),(25,162,140)).save(root/"图像.png")
(root/"工作记录.txt").write_text(name,encoding="utf-8")
def row(sid,title):
    return dict(id=sid,agent="Codex",project="演示项目",status="done",title=title,cwd=str(root),
        tokens=4212,seconds=83,preview="已完成",updated=int(time.time()),end=int(time.time()),queue=0,
        events=[dict(role="agent",time=int(time.time()*1000),
                     text="**完成了演示。**\n\n|A|B|\n|---|---|\n|1|2|\n\n```python\nprint(42)\n```\n[文档](https://example.com)\n![预览](图像.png)\n[文件](工作记录.txt)")])
sid="codex-11111111-1111-1111-1111-111111111111"
rows={sid:row(sid,name+"的测试会话")}
if port==18352:
    import threading
    def demo():
        with live.owned(sid) as t:
            while t.state!="stopping":
                if t.state=="pausing":
                    if not t.wait_for_resume():
                        break
                t.delta("demo","实时")
                time.sleep(.3)
    threading.Thread(target=demo,daemon=True).start()
app.catalog.read=lambda **kw:(rows,[])
def fake_create(cwd,old,text,keys,started,settings,*,fork=False):
    if fork:
        assert old and settings.mode=='goal' and settings.effort=='high' and text=='继续原任务'
        new='codex-'+str(uuid4())
        rows[new]=row(new,'分支会话')
        started(new)
        return '分支执行完成'
    assert settings.mode=="goal" and settings.effort=="high"
    assert settings.model=="test-large"
    assert len(settings.files)==1 and settings.files[0].path.read_bytes()==b"test"*10000
    assert settings.files[0].path.is_relative_to(root)
    assert sorted(keys)==["test","test2"]
    new="codex-"+str(uuid4())
    rows[new]=row(new,text)
    with (root/"received.txt").open("a") as f:f.write("NEW\n")
    started(new)
    return "done"
bridge.run_codex=fake_create
def fake_send(r,text,notify,keys,settings):
    if text=="继续原任务":
        raise bridge.WriterBusy("desktop")
    assert settings.mode=="plan" and settings.effort=="xhigh"
    assert settings.files[0].image and settings.files[0].path.is_relative_to(root)
    assert keys==["test2"]
    with (root/"received.txt").open("a") as f:f.write("FOLLOW\n")
    return "ok"
agents.send=fake_send
uvicorn.run(app.phone,host="127.0.0.1",port=port,log_level="error",access_log=False)
