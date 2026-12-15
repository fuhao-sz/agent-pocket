import io
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient
import agents
import app
import controls
import live
import localized
import peers


class DemoCLI:
    def __init__(self, lines, **options):
        self.stdin=io.BytesIO()
        self.stdout=io.BytesIO(b"".join(json.dumps(r).encode()+b"\n" for r in lines))
        self.returncode=0

    def __enter__(self):
        return self

    def __exit__(self,*args):
        pass

    def poll(self):
        return self.returncode

    def wait(self,timeout):
        return self.returncode


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        self.sid="codex-"+str(uuid4())
        self.phone=TestClient(app.admin,base_url="http://127.0.0.1:8765",headers={
            "Origin":"http://127.0.0.1:8765","X-Pocket":"1"})
        self.phone.cookies.set("pocket_local",app.desktop_token)

    def test_locales(self):
        for lang in ["zh","en"]:
            self.phone.cookies.set("pocket_lang",lang)
            self.assertIn("/ui/"+lang+"/app.js",self.phone.get("/").text)
            for script in localized.SCRIPTS:
                result=self.phone.get("/ui/"+lang+"/"+script)
                self.assertEqual(result.status_code,200)
                if lang=="en":
                    self.assertNotRegex(result.text,r"[\u4e00-\u9fff]")
        self.assertEqual(self.phone.get("/ui/en/agents.py").status_code,404)
        self.assertEqual(app.setup()["version"],"2.6.0")

    def test_delta_and_job_identity(self):
        with live.owned(self.sid) as t:
            def message(method,delta,sid=self.sid):
                t.observe({"method":method,"params":{"threadId":sid[6:],"itemId":"visible","delta":delta}})
            message("item/reasoning/textDelta","private")
            message("item/agentMessage/delta","other","codex-other")
            message("item/agentMessage/delta","first ")
            message("item/agentMessage/delta","second")
            self.assertEqual(live.snapshot(self.sid)["text"],"first second")
            self.assertNotIn("text",live.snapshot(self.sid,False))
            url="/api/task/"+self.sid+"/pause"
            self.assertEqual(self.phone.post(url,json={"job":"1"*24}).status_code,409)
            self.assertEqual(self.phone.post(url,json={"job":t.id}).json()["state"],"pausing")
            self.assertEqual(self.phone.post(url,json={"job":t.id}).status_code,409)
        self.assertIsNone(live.snapshot(self.sid))
        self.assertEqual(self.phone.get("/api/live/"+self.sid).text,"data: null\n\n")
        self.assertIsNone(peers._allowed.fullmatch("task/"+self.sid+"/delete"))

    def test_claude_stream_and_usage(self):
        record={"type":"stream_event","event":{"delta":{"type":"text_delta","text":"Hello"}}}
        result=DemoCLI([record,{"type":"result","is_error":False}])
        with patch("live.subprocess.Popen",return_value=result) as cli,patch.object(live.Task,"delta") as delta:
            row=dict(id="claude-"+str(uuid4()),new=True,cwd=".")
            self.assertIn("完成",live.run_claude("claude",row,["--model","opus"],"message"))
            delta.assert_called_once_with("reply","Hello")
            args=cli.call_args.args[0]
            self.assertIn("--include-partial-messages",args)
            self.assertIn("opus",args)
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"sample.jsonl"
            msg=dict(timestamp="2026-01-01T00:00:00Z",type="assistant",
                     message=dict(id="part",usage={"input_tokens":12,"output_tokens":3},
                         content=[dict(type="text",text="ok")],stop_reason="end_turn"))
            p.write_text((json.dumps(msg)+"\n")*2,"utf8")
            self.assertEqual(agents.claude_thread(p,0,p.stat().st_size)["tokens"],15)

    def test_quota_and_models(self):
        with patch.object(live,"_quota",{}):
            live.rate_limits(dict(primary={"usedPercent":23,"windowDurationMins":300},credits="private"))
            data=self.phone.get("/api/quota").json()
            self.assertEqual(data["windows"][0]["usedPercent"],23)
            self.assertNotIn("private",str(data))
        class RPC:
            def call(self,*args):
                return {"data":[dict(model="one",supportedReasoningEfforts=[{"reasoningEffort":"high"}])]}
        rpc=RPC()
        for options in (controls.Settings(model="two"),controls.Settings(model="one",effort="max")):
            with self.assertRaises(ValueError):
                controls.turn_params(rpc,{"model":"old"},options)
        self.assertEqual(controls.turn_params(rpc,{"model":"old"},controls.Settings(model="one"))["model"],"one")

    def test_older_index_optional_fields(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(agents,"CODEX",Path(tmp)):
            with sqlite3.connect(Path(tmp)/"state_5.sqlite") as db:
                db.execute("CREATE TABLE threads (id,title,cwd,updated_at,archived,source)")
                db.execute("INSERT INTO threads VALUES (?,?,?,?,0,'cli')",(self.sid[6:],"mock",tmp,20))
            db.close()
            with sqlite3.connect(Path(tmp)/"thread_history_1.sqlite") as db:
                db.execute("CREATE TABLE thread_turns (thread_id,status,started_at,completed_at,turn_id,rollout_ordinal)")
                db.execute("INSERT INTO thread_turns VALUES (?,'completed',3,15,'x',1)",(self.sid[6:],))
                db.execute("CREATE TABLE thread_items (thread_id,rollout_ordinal,created_at_ms,item_json,item_type)")
            db.close()
            row=next(agents.codex_threads())
            self.assertEqual(row["seconds"],12)
            self.assertIsNone(row["tokens"])
