"""Local Codex CLI with an isolated home and a localhost-only canned Responses endpoint."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import sys
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import agents
import bridge
import controls
import uploads
import io
from PIL import Image
import wave
import time

calls=[]


class Mock(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def do_POST(self):
        calls.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
        if "long-live-fixture" in str(calls[-1]["input"])[-220:]:
            time.sleep(1.4)
        time.sleep(.12)
        self.send_response(200)
        self.send_header("Content-Type","text/event-stream")
        self.end_headers()
        item=dict(type="message",role="assistant",id="msg_1",status="completed",
                  content=[dict(type="output_text",text="本地测试成功",annotations=[])])
        for msg in [dict(type="response.created",response=dict(id="resp_1")),
                    dict(type="response.output_item.added",output_index=0,item=dict(item,content=[])),
                    dict(type="response.output_text.delta",output_index=0,content_index=0,item_id="msg_1",delta="本地测试成功"),
                    dict(type="response.output_item.done",output_index=0,item=item),
                    dict(type="response.completed",response=dict(id="resp_1",status="completed",output=[item]))]:
            self.wfile.write(("data: "+json.dumps(msg)+"\n\n").encode())
        self.wfile.flush()


with TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
    project=Path(tmp)/"中文项目"
    project.mkdir()
    skill=Path(tmp)/"skills/fixture/SKILL.md"
    skill.parent.mkdir(parents=True)
    skill.write_text("---\nname: fixture\ndescription: Local smoke test only.\n---\nReply with a test result.",encoding="utf-8")
    server=ThreadingHTTPServer(("127.0.0.1",0),Mock)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    (Path(tmp)/"config.toml").write_text(f"""
model = "gpt-6.3-astra"
model_provider = "localtest"
[model_providers.localtest]
name = "Local canned test"
base_url = "http://127.0.0.1:{server.server_port}/v1"
wire_api = "responses"
request_max_retries = 0
stream_max_retries = 0
""","utf-8")
    env={k:v for k,v in os.environ.items() if not k.startswith(("OPENAI","CODEX"))}
    env["CODEX_HOME"]=tmp
    ids=[]
    with patch.dict(os.environ,env,clear=True), patch.object(agents,"CODEX",Path(tmp)):
        try:
            key=next(k for k,v in bridge.options("codex",project).items() if v["name"]=="fixture")
            print(bridge.run_codex(project,None,"本地测试",[key],ids.append),flush=True)
            print(bridge.run_codex(project,ids[0].removeprefix("codex-"),"测试续聊",[],ids.append),flush=True)
            tid=ids[0].removeprefix("codex-")
            with bridge.connection(project) as owner:
                owner.call("thread/resume",dict(threadId=tid,excludeTurns=True))
                state=agents.send(dict(id=ids[0],cwd=str(project),status="done",queue=0),
                                  "原会话仍在桌面打开",print,[key])
                assert "已加入原会话队列" in state
                queued=owner.call("thread/queue/list",dict(threadId=tid))["data"]
                assert len(queued)==1
                assert "原会话仍在桌面打开" in queued[0]["input"][0]["text"]
                assert queued[0]["input"][1]["type"]=="skill"
                turn=owner.call("thread/queue/start",dict(threadId=tid,queuedSubmissionId=queued[0]["id"]))
                owner.finish(turn["turn"]["id"])
                assert not owner.call("thread/queue/list",dict(threadId=tid))["data"]
                print("writer conflict: original owner received and processed exactly one queued message")
            media=[]
            data=io.BytesIO()
            Image.new('RGB',(64,64)).save(data,"PNG")
            media.append(uploads.save(Path(tmp),'fixture','demo.png',data.getvalue())["id"])
            voice=io.BytesIO()
            with wave.open(voice,'wb') as wav:
                wav.setnchannels(1)
                wav.setsampwidth(2)
                wav.setframerate(16000)
                wav.writeframes(bytes(32000))
            media.append(uploads.save(Path(tmp),'fixture','demo.voice.wav',voice.getvalue())["id"])
            files=uploads.resolve(Path(tmp),'fixture',media)
            other=[]
            bridge.run_codex(project,None,"plan",[],other.append,controls.Settings("plan","high",files,"gpt-6.3-astra"))
            payload=calls[-1]
            bridge.run_codex(project,None,"select model",[],other.append,controls.Settings("default","medium",(),"gpt-6.2-sol"))
            assert calls[-1]["model"]=="gpt-6.2-sol" and calls[-1]["reasoning"]["effort"]=="medium"
            assert payload["reasoning"]["effort"]=="high"
            kinds={p["type"] for m in payload["input"] if m.get("role")=="user" for p in m["content"]}
            assert {"input_audio","input_image"}.issubset(kinds)
            assert "plan mode" in json.dumps(payload).lower()
            def pause():
                for _ in range(200):
                    if other and controls.can_pause(other[-1]):
                        controls.request_pause(other[-1])
                        return
                    time.sleep(.05)
            threading.Thread(target=pause,daemon=True).start()
            before=len(calls)
            info=bridge.run_codex(project,None,"goal",[],other.append,controls.Settings("goal","medium"))
            assert "暂停" in info and len(calls)==before+1
            print("Native plan, effort, local image, voice, goal and pause verified")
            import app
            from fastapi.testclient import TestClient
            app.net.url="https://example.test"
            app.DATA=Path(tmp)/"data"
            phone=TestClient(app.phone,base_url=app.net.url,headers={"origin":app.net.url,"x-pocket":"1"})
            code=app.configure(app.Mode(mode="renew"))["code"]
            phone.post("/api/login",json={"code":code}).raise_for_status()
            target="/api/sessions/"+ids[0]
            attachment=phone.post("/api/uploads?name=photo.png",content=data.getvalue()).json()["id"]
            from uuid import uuid4
            before=len(calls)
            msg=dict(key=uuid4().hex,text="goal during writer conflict",mode="goal",effort="high",files=[attachment],tools=[key])
            def paused_job(body):
                for _ in range(300):
                    if body["key"] not in app.outbox:
                        result=app.receipts[body["key"]]
                        assert result["state"]=="sent" and "暂停" in result["info"],result["info"]
                        return result
                    sid=app.receipts[body["key"]].get("branch",ids[0])
                    if controls.can_pause(sid):
                        controls.request_pause(sid)
                    time.sleep(.04)
                raise AssertionError("did not finish")
            with bridge.connection(project) as owner:
                owner.call("thread/resume",dict(threadId=tid,excludeTurns=True))
                receipt=phone.post(target,json=msg).json()
                assert receipt["state"]=="waiting",receipt
                assert not owner.call("thread/queue/list",dict(threadId=tid))["data"]
                assert len(calls)==before
            app.outbox[msg["key"]].wake.set()
            paused_job(msg)
            assert len(calls)==before+1 and calls[-1]["reasoning"]["effort"]=="high"
            assert 'input_image' in json.dumps(calls[-1]) and 'fixture' in json.dumps(calls[-1])
            assert next(r for r in agents.codex_threads() if r["id"]==ids[0])["goal"]=="paused"
            with bridge.connection(project) as owner:
                owner.call("thread/resume",dict(threadId=tid,excludeTurns=True))
                msg.update(key=uuid4().hex,text="forked objective",effort="medium")
                receipt=phone.post(target,json=msg).json()
                assert receipt["state"]=="waiting"
                phone.post("/api/outbox/"+msg["key"]+"/fork",json={}).raise_for_status()
                result=paused_job(msg)
                assert result["branch"]!=ids[0]
                assert owner.call("thread/goal/get",dict(threadId=tid))["goal"]["objective"]=="goal during writer conflict"
                assert len(calls)==before+2 and calls[-1]["reasoning"]["effort"]=="medium"
                assert "forked objective" in json.dumps(calls[-1]) and "Start original" not in json.dumps(calls[-1])
                assert "原会话仍在桌面打开" in json.dumps(calls[-1],ensure_ascii=False)
                assert not owner.call("thread/queue/list",dict(threadId=tid))["data"]
                print("Busy original resumed exactly once with native Goal, high, image and skill. Explicit fork retained history and original goal.")

            import live
            def wait_for(test):
                for _ in range(200):
                    if test():
                        return
                    time.sleep(.05)
                raise AssertionError("task transition timed out")
            def check_control(action):
                task_ids=[]
                result=[]
                def run():
                    result.append(bridge.run_codex(project,None,"long-live-fixture",[],task_ids.append))
                worker=threading.Thread(target=run)
                worker.start()
                wait_for(lambda:task_ids and live.snapshot(task_ids[0]))
                session=task_ids[0]
                token=live.snapshot(session)["job"]
                time.sleep(.25)
                path="/api/task/"+session+"/"
                phone.post(path+action,json=dict(job=token)).raise_for_status()
                if action=="pause":
                    wait_for(lambda:(live.snapshot(session) or {}).get("state")=="paused")
                    phone.post(path+"resume",json=dict(job=token)).raise_for_status()
                worker.join(12)
                assert result and ("完成" if action=="pause" else "已停止") in result[0],result
                assert not live.snapshot(session)
                assert phone.post(path+"stop",json=dict(job=token)).status_code==409
            check_control("pause")
            check_control("stop")
            print("Native Codex pause, resume, stop, stale job protection OK")
        finally:
            with agents.connect("state_5.sqlite") as db:
                print("sources",db.execute("select source,history_mode,originator,length(title) from threads").fetchall())
            with agents.connect("thread_history_1.sqlite") as db:
                print("turns",db.execute("select status,count(*) from thread_turns group by status").fetchall())
                text=db.execute("select item_json from thread_items where item_type='userMessage' order by rollout_ordinal limit 1").fetchone()
                if text:
                    assert any(part.get("type")=="skill" and part.get("name")=="fixture"
                               for part in json.loads(text[0])["content"])
            rows=list(agents.codex_threads())
            print("visible",len(rows),[len(x['events']) for x in rows])
        assert ids[0]==ids[1]
        assert len(ids)==2
        assert all(row["events"][-1]["text"]=="本地测试成功" for row in rows if row["status"]!="stopped")
        assert any(r.get("goal")=="paused" for r in rows)
    server.shutdown()
