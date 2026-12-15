from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
import time
from uuid import uuid4

from fastapi.testclient import TestClient

import agents
import app
import artifacts
import bridge
import jobs
import controls
import groups
import uploads
import os
import peers


class WorkspaceTests(TestCase):
    def setUp(self):
        tmp=self.enterContext(TemporaryDirectory())
        # Match the resolved data directory used by the app, even with 8.3 TEMP paths.
        self.root=Path(tmp).resolve()
        self.folder=self.root/"项目"
        self.folder.mkdir()
        self.file=self.folder/"my report (2).pdf"
        self.file.write_bytes(b"%PDF-demo")
        self.sid="codex-"+str(uuid4())
        self.row=dict(id=self.sid,cwd=str(self.folder),agent="Codex",updated=10,status="done",
            events=[dict(role="agent",text="[报告](my%20report%20(2).pdf)"),
                    dict(role="user",text="[报告](my%20report%20(2).pdf)")])
        self.enterContext(patch.object(app,"DATA",self.root))
        self.enterContext(patch.object(app,"devices",{}))
        self.enterContext(patch.object(app,"starts",jobs.Starts()))
        self.enterContext(patch.object(app.net,"url","https://test.example"))
        self.enterContext(patch.object(app.catalog,"read",return_value=({self.sid:self.row},[])))
        self.phone=TestClient(app.phone,base_url=app.net.url,headers={"origin":app.net.url,"x-pocket":"1"})
        self.pin=app.configure(app.Mode(mode="renew"))["code"]
        self.phone.post("/api/login",json={"code":self.pin})

    def test_files(self):
        events=self.phone.get("/api/sessions/"+self.sid).json()["events"]
        self.assertNotIn("files",events[1])
        item=events[0]["files"][0]
        self.assertEqual(item["kind"],"pdf")
        url="/api/files/"+self.sid+"/"+item["id"]
        self.assertEqual(401,TestClient(app.phone,base_url=app.net.url).get(url).status_code)
        self.assertEqual(b"%PDF-demo",self.phone.get(url).content)
        self.assertEqual(b"PDF",self.phone.get(url,headers={"Range":"bytes=1-3"}).content)
        self.assertEqual(404,self.phone.get(url.replace(self.sid,"wrong")).status_code)
        self.assertIn("attachment",self.phone.get(url+"?download=true").headers["content-disposition"])
        self.file.write_bytes(b"new")
        self.assertEqual(410,self.phone.get(url).status_code)

    def test_protected_files(self):
        for path in [self.root/"other.txt",self.folder/"auth.json",self.folder/".ssh"/"pub.txt"]:
            path.parent.mkdir(exist_ok=True)
            path.write_text("not an artifact")
            self.assertIsNone(artifacts.allowed(str(path),self.folder))
        for raw in ["../other.txt","%2e%2e/other.txt","//server/share/a.png","file://remote/test.txt"]:
            self.assertIsNone(artifacts.allowed(raw,self.folder))

    def test_codex_visualizations(self):
        image=self.root/"visualizations"/"2026"/"12"/"14"/self.sid[6:]/"preview.png"
        image.parent.mkdir(parents=True)
        image.write_bytes(b"png")
        with patch.object(agents,"CODEX",self.root):
            self.assertEqual(artifacts.result_root(str(image),self.row),image.parent)
            other=dict(self.row,id="codex-"+str(uuid4()))
            self.assertIsNone(artifacts.result_root(str(image),other))
            self.assertIsNone(artifacts.result_root(str(image.with_suffix(".json")),self.row))

    def test_project_allowlist_and_creation(self):
        project=dict(id="registered",path=str(self.folder),name="项目")
        body=dict(key=uuid4().hex,provider="codex",text="test",tools=["a"],project=str(self.root))
        with patch.object(bridge,"projects",return_value={"registered":project}),patch.object(bridge,"run_codex") as run:
            self.assertEqual(404,self.phone.post("/api/start",json=body).status_code)
            run.assert_not_called()
            def fake(cwd,sid,text,keys,started,settings):
                started("codex-"+str(uuid4()))
                return "done"
            run.side_effect=fake
            body["project"]="registered"
            for i in range(2):
                self.assertEqual(200,self.phone.post("/api/start",json=body).status_code)
            run.assert_called_once()
            self.assertEqual(run.call_args.args[:4],(str(self.folder),None,"test",("a",)))
            self.assertEqual(409,self.phone.post("/api/start",json={**body,"text":"new"}).status_code)
            self.assertEqual(404,self.phone.post("/api/folders",json={"path":str(self.folder)}).status_code)

    def test_native_skill_and_plugin(self):
        selected=[dict(name="example",kind="skill",path="D:/skills/example/SKILL.md"),
                  dict(name="github",kind="plugin",path="plugin://github@openai-api-curated")]
        opts=bridge.inputs("任务",selected)
        self.assertEqual(["text","skill","mention"],[part["type"] for part in opts])
        self.assertIn("$example",opts[0]["text"])
        self.assertIn("plugin://github@",opts[0]["text"])
        with self.assertRaises(ValueError):
            bridge.resolve(["not installed"],{})

    def test_background(self):
        with patch.object(bridge,"run_codex",return_value="ok") as run,patch.object(agents.os,"startfile",create=True) as popup:
            self.assertEqual("ok",agents.send(self.row,"hello",lambda info:None))
            self.assertEqual(run.call_args.args[1],self.sid[6:])
            popup.assert_not_called()

    def test_only_conflict_before_turn_uses_queue(self):
        tid=self.sid[6:]
        with patch.object(bridge,"connection") as connect,patch.object(bridge,"enqueue_owned") as enqueue:
            rpc=connect.return_value.__enter__.return_value
            rpc.call.side_effect=ValueError("thread missing")
            with self.assertRaises(ValueError):
                bridge.run_codex(self.folder,tid,"hello",[],lambda _:None)
            rpc.call.side_effect=[{"thread":{"id":tid}},ValueError("timeout")]
            with self.assertRaises(ValueError):
                bridge.run_codex(self.folder,tid,"hello",[],lambda _:None)
            enqueue.assert_not_called()
        with self.assertRaises(bridge.WriterBusy):
            bridge.check_rpc_error("thread/resume",{"threadId":tid},
                                   {"code":-32600,"message":f"thread {tid} already has an active writer"})
        with self.assertRaises(ValueError) as error:
            bridge.check_rpc_error("thread/resume",{"threadId":tid},
                                   {"code":-32600,"message":"thread not found"})
        self.assertNotIsInstance(error.exception,bridge.WriterBusy)

    def test_project_groups(self):
        a,b=self.root/"a"/"demo",self.root/"b"/"demo"
        entries=[Path.home(),Path.home()/"Documents/Codex/2026-12-15/session-name",a,a/"src",b]
        rows=groups.group_rows({i:dict(self.row,cwd=str(path)) for i,path in enumerate(entries)},
            {"a":dict(path=str(a),id="a",name="demo")})
        self.assertEqual([r["group"] for r in rows[:4]],["default","default","a","a"])
        self.assertNotEqual(rows[4]["group"],rows[2]["group"])
        self.assertNotEqual(rows[4]["groupPath"],rows[2]["groupPath"])

    def test_attachments_scoped_and_expire(self):
        path="/api/uploads?name=report.pdf"
        other=TestClient(app.phone,base_url=app.net.url,headers={"origin":app.net.url,"x-pocket":"1"})
        self.assertEqual(401,other.post(path,content=b"a").status_code)
        self.assertEqual(400,self.phone.post("/api/uploads?name=hello.png",content=b"invalid").status_code)
        self.assertEqual(400,self.phone.post("/api/uploads?name=hello.exe",content=b"invalid").status_code)
        self.assertEqual(413,self.phone.post("/api/start",content=b"x"*30000).status_code)
        response=self.phone.post(path,content=b"x"*30000)
        self.assertEqual(200,response.status_code,response.text)
        data=response.json()
        body=dict(key=uuid4().hex,text="read",files=[data["id"]],mode="plan",effort="high")
        code=app.configure(app.Mode(mode="renew"))["code"]
        other.post("/api/login",json={"code":code})
        url="/api/sessions/"+self.sid
        self.assertEqual(404,other.post(url,json=body).status_code)
        with patch.object(agents,"send",return_value="ok") as send:
            self.assertEqual(200,self.phone.post(url,json=body).status_code)
            self.assertEqual(200,self.phone.post(url,json=body).status_code)
            send.assert_called_once()
            settings=send.call_args.args[-1]
            self.assertEqual(settings.mode,"plan")
            self.assertEqual(settings.effort,"high")
            self.assertEqual(settings.files[0].path.read_bytes(),b"x"*30000)
            self.assertEqual(409,self.phone.post(url,json=dict(body,effort="low")).status_code)
            os.utime(settings.files[0].path,(1,1))
            uploads.cleanup(self.root/"uploads")
            self.assertFalse(settings.files[0].path.exists())
            self.assertEqual(404,self.phone.post(url,json=body).status_code)

    def wait_outbox(self,key):
        for i in range(200):
            if key not in app.outbox:
                return
            time.sleep(.01)
        self.fail("waiting job did not finish")

    def test_busy_waits_cancel_or_fork(self):
        url="/api/sessions/"+self.sid
        body=dict(key=uuid4().hex,text="run",mode="goal",effort="high")
        self.row["status"]="running"
        with patch.object(agents,"send") as send:
            self.assertEqual("waiting",self.phone.post(url,json=body).json()["state"])
            self.assertEqual("waiting",self.phone.post(url,json=body).json()["state"])
            self.assertEqual(409,self.phone.post(url,json=dict(body,key=uuid4().hex)).status_code)
            self.assertEqual(200,self.phone.post("/api/outbox/"+body["key"]+"/cancel",json={}).status_code)
            self.wait_outbox(body["key"])
            self.assertEqual("cancelled",app.receipts[body["key"]]["state"])
            send.assert_not_called()
        body["key"]=uuid4().hex
        self.row["status"]="done"
        with patch.object(agents,"send",side_effect=bridge.WriterBusy("busy")),patch.object(bridge,"run_codex") as fork:
            fork.return_value="done"
            response=self.phone.post(url,json=body).json()
            self.assertEqual(response["state"],"waiting")
            other=TestClient(app.phone,base_url=app.net.url,headers={"origin":app.net.url,"x-pocket":"1"})
            code=app.configure(app.Mode(mode="renew"))["code"]
            other.post("/api/login",json={"code":code})
            path="/api/outbox/"+body["key"]+"/fork"
            self.assertEqual(404,other.post(path,json={}).status_code)
            self.assertEqual(200,self.phone.post(path,json={}).status_code)
            self.wait_outbox(body["key"])
            self.assertNotEqual(200,self.phone.post(path,json={}).status_code)
            fork.assert_called_once()
            self.assertTrue(fork.call_args.kwargs["fork"])
            self.assertEqual(fork.call_args.args[-1].mode,"goal")
            self.assertEqual(fork.call_args.args[-1].effort,"high")

    def test_resume_after_release_and_never_replay_timeout(self):
        url="/api/sessions/"+self.sid
        body=dict(key=uuid4().hex,text="run",mode="goal")
        with patch.object(agents,"send",side_effect=[bridge.WriterBusy("busy"),"done"]) as send:
            self.assertEqual("waiting",self.phone.post(url,json=body).json()["state"])
            app.outbox[body["key"]].wake.set()
            self.wait_outbox(body["key"])
            self.assertEqual("sent",app.receipts[body["key"]]["state"])
            self.assertEqual(send.call_count,2)
        with patch.object(agents,"send",side_effect=ValueError("timeout")) as send:
            self.assertEqual("error",self.phone.post(url,json=dict(body,key=uuid4().hex)).json()["state"])
            send.assert_called_once()

    def test_local_voice(self):
        import dictation
        url="/api/dictate"
        self.assertEqual(401,TestClient(app.phone,base_url=app.net.url,headers={"origin":app.net.url,"x-pocket":"1"}).post(url,content=b"a").status_code)
        self.assertEqual(413,self.phone.post(url,content=b"x"*2000001).status_code)
        if not dictation.available():
            self.assertEqual(503,self.phone.post(url,content=b"bad").status_code)
            return
        self.assertEqual(400,self.phone.post(url,content=b"bad").status_code)
        sample=dictation.MODEL/"test_wavs/0.wav"
        if sample.exists():
            response=self.phone.post(url,content=sample.read_bytes())
            self.assertIn("研究",response.json()["text"])
            self.assertFalse((self.root/"uploads").exists())

    def test_claude_settings(self):
        row=dict(self.row,id="claude-"+str(uuid4()),new=True)
        with patch.object(agents,"claude_exe",return_value="claude.exe"),patch("live.run_claude") as run:
            agents.send(row,"hello",lambda _:None,settings=controls.Settings("plan","medium"))
            args=run.call_args.args[2]
            self.assertEqual(args[args.index("--effort")+1],"medium")
            self.assertEqual(args[args.index("--permission-mode")+1],"plan")
            with self.assertRaises(ValueError):
                agents.send(row,"hello",lambda _:None,settings=controls.Settings("goal"))

    def test_peer_boundaries(self):
        with patch.object(peers,"discover",return_value={}):
            with self.assertRaises(app.HTTPException):
                peers.origin("not-a-peer.example")
        with self.assertRaises(app.HTTPException):
            peers.relay({},"network","GET",{},b"")
        self.assertEqual(404,self.phone.get("/api/remote/unknown/sessions").status_code)
        with patch.object(peers,"pair",return_value=dict(id="fake",host="computer",auth="internal")):
            self.phone.post("/api/hosts",json={"host":"computer","code":"12345678"})
        self.assertNotIn("internal",str(app.state()))
        self.assertNotIn("internal",self.phone.get("/api/hosts").text)
        other=TestClient(app.phone,base_url=app.net.url,headers={"origin":app.net.url,"x-pocket":"1"})
        code=app.configure(app.Mode(mode="renew"))["code"]
        other.post("/api/login",json={"code":code})
        self.assertEqual(404,other.get("/api/remote/fake/sessions").status_code)
