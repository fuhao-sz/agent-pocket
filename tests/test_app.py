import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch
import uuid

from fastapi.testclient import TestClient
import app
import agents


class PocketTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.patch = patch.object(app, "DATA", Path(self.tmp.name))
        self.patch.start()
        self.addCleanup(self.patch.stop)
        app.devices.clear()
        app.receipts.clear()
        app.net.url = "https://test.example"
        self.phone = TestClient(app.phone, base_url=app.net.url)
        self.headers = {"Origin":app.net.url,"X-Pocket":"1"}
        self.sid = "codex-"+str(uuid.uuid4())
        self.row = dict(id=self.sid, agent="Codex", cwd="secret", events=[], updated=1)
        catalog = patch.object(app.catalog,"read",return_value=({self.sid:self.row},[]))
        catalog.start()
        self.addCleanup(catalog.stop)

    def login(self):
        code = app.configure(app.Mode(mode="renew"))["code"]
        self.assertEqual(200,self.phone.post("/api/login", json={"code":code}, headers=self.headers).status_code)
        return code

    def test_access(self):
        self.assertEqual(401, self.phone.get("/api/sessions").status_code)
        code = self.login()
        self.assertEqual(403,self.phone.post("/api/login",json={"code":code},headers=self.headers).status_code)
        res = self.phone.get("/api/sessions")
        self.assertEqual(res.status_code,200)
        self.assertNotIn("secret",res.text)
        self.assertFalse(res.json()["admin"])
        self.assertEqual(404,self.phone.get("/api/network").status_code)
        self.assertEqual(403,self.phone.post("/api/logout",json={}).status_code)
        app.revoke(next(iter(app.devices.values()))["id"])
        self.assertEqual(401,self.phone.get("/api/sessions").status_code)

    def test_expiry_and_guess_limit(self):
        for i in range(2):
            code = app.configure(app.Mode(mode="renew"))["code"]
            if i:
                app.expires = 0
            else:
                for _ in range(6):
                    self.phone.post("/api/login",json={"code":"x"},headers=self.headers)
            self.assertEqual(403,self.phone.post("/api/login",json={"code":code},headers=self.headers).status_code)

    def test_delivery(self):
        self.login()
        data = {"key":str(uuid.uuid4()),"text":"测试\n\" & echo 你好"}
        url = "/api/sessions/"+self.sid
        with patch.object(agents,"codex_exe",return_value="codex.exe"), patch.object(agents.subprocess,"run") as run, patch.object(agents.os,"startfile",side_effect=OSError,create=True):
            run.return_value=subprocess.CompletedProcess([],0,"queued","could not resume thread")
            for _ in range(2):
                self.assertEqual(200,self.phone.post(url,json=data,headers=self.headers).status_code)
            for _ in range(100):
                if not app.pending:
                    break
                time.sleep(.01)
            run.assert_called_once()
            self.assertEqual(run.call_args.args[0],["codex.exe","queue","--thread",self.sid[6:],"--message="+data["text"],"--resume"])
            self.assertNotIn("shell",run.call_args.kwargs)
            self.assertIn("未能自动唤醒",self.phone.get(url).json()["receipts"][0]["info"])
            self.assertEqual(404,self.phone.post(url+"x",json=data,headers=self.headers).status_code)
            self.assertEqual(409,self.phone.post(url,json={**data,"text":"different"},headers=self.headers).status_code)

    def test_claude_live_protection(self):
        sid=str(uuid.uuid4())
        row=dict(id="claude-"+sid,cwd=self.tmp.name,status="done")
        with patch.object(agents,"claude_exe",return_value="claude.exe"), patch.object(agents.subprocess,"run") as run:
            run.return_value=subprocess.CompletedProcess([],0,json.dumps([{"sessionId":sid}]),"")
            with self.assertRaises(ValueError):
                agents.send(row,"hello",print)
            run.assert_called_once()
            run.return_value=subprocess.CompletedProcess([],0,"[]","")
            with patch("live.run_claude",return_value="完成") as start:
                self.assertIn("完成",agents.send(row,"中文",lambda s:None))
                self.assertEqual("中文",start.call_args.args[-1])
                self.assertEqual(row,start.call_args.args[1])

    def test_filtered_events(self):
        self.assertIsNone(agents.event("user","<environment_context>secret",0))
        self.assertNotIn("secret",agents.clean("token=secret"))
        file=Path(self.tmp.name)/(str(uuid.uuid4())+".jsonl")
        base=dict(timestamp="2026-02-12T00:00:00Z")
        records=[dict(base,type="user",message={"content":"hello"}),
                 dict(base,type="assistant",message={"content":[{"type":"thinking","text":"secret"},
                  {"type":"text","text":"ok"}],"stop_reason":"end_turn"})]
        file.write_text("\n".join(map(json.dumps,records)),encoding="utf8")
        row=agents.claude_thread(file,0,file.stat().st_size)
        self.assertEqual("done",row["status"])
        self.assertNotIn("secret",str(row))


if __name__=="__main__":
    unittest.main()
