import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import http_ece
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient

import app
import push


class PushTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.enterContext(patch.object(app, "DATA", Path(temp.name)))
        self.enterContext(patch.object(app, "devices", {}))
        self.enterContext(patch.object(app, "watchers", {}))
        self.enterContext(patch.object(app, "inboxes", {}))
        self.enterContext(patch.object(app.net, "url", "https://test.example:8443"))
        self.phone = TestClient(app.phone, base_url=app.net.url,
                                headers={"Origin":app.net.url, "X-Pocket":"1"})
        self.sid = "codex-"+str(uuid4())
        self.row = dict(id=self.sid, status="done", start=1, end=2, turn="first",
                        agent="Codex", title="private title", preview="private data")
        self.rows = {self.sid:self.row}
        self.enterContext(patch.object(app.catalog, "read", return_value=(self.rows, [])))
        self.private = ec.generate_private_key(ec.SECP256R1())
        pub = self.private.public_key().public_bytes(serialization.Encoding.X962,
                                                   serialization.PublicFormat.UncompressedPoint)
        self.auth = os.urandom(16)
        self.sub = {"endpoint":"https://fcm.googleapis.com/wp/test-endpoint",
                    "keys":{"p256dh":push.encode(pub), "auth":push.encode(self.auth)}}

    def activate(self):
        code = app.configure(app.Mode(mode="renew"))["code"]
        self.assertEqual(self.phone.post("/api/login",json={"code":code}).status_code,200)
        self.assertEqual(self.phone.post("/api/push",json=self.sub).status_code,200)
        self.key = next(iter(app.devices))
        self.sealed = app.devices[self.key]["push"]

    def test_encryption_and_persistence(self):
        self.activate()
        config = self.phone.get("/api/push").json()
        self.assertTrue(config["enabled"])
        self.assertEqual(config["publicKey"],push.public_key(app.DATA))
        self.assertNotIn("test-endpoint",(app.DATA/"devices.json").read_text())
        self.assertNotIn(self.sealed,str(app.state()))
        app.devices.clear()
        app.load()
        with patch.object(push.httpx,"post") as post:
            post.return_value.status_code=201
            self.assertEqual(self.phone.post("/api/push/test",json={}).status_code,200)
            self.assertEqual(self.phone.post("/api/push/test",json={}).status_code,429)
            post.assert_called_once()
            args = post.call_args.kwargs
            self.assertFalse(args["follow_redirects"])
            self.assertIn(config["publicKey"],args["headers"]["Authorization"])
            plain = http_ece.decrypt(args["content"],private_key=self.private,
                                     auth_secret=self.auth,version="aes128gcm")
            self.assertIn("测试通知",json.loads(plain)["title"])

    def test_events_and_no_replay(self):
        self.activate()
        with patch.object(app.push_pool,"submit") as send:
            app.check_changes()
            send.assert_not_called()
            self.row.update(status="running",turn="second")
            app.check_changes()
            send.assert_not_called()
            for status in ["waiting","failed","done"]:
                self.row.update(status=status)
                app.check_changes()
                app.check_changes()
            self.assertEqual(send.call_count,3)
            self.assertNotIn("private",str(send.call_args.args[-1]))
            self.assertEqual(send.call_args.args[-1]["session"], self.sid)
            self.row.update(turn="third")
            app.check_changes()
            self.assertEqual(send.call_count,4)
            self.assertEqual(self.phone.post("/api/push/off",json={}).status_code,200)
            self.row.update(turn="fourth")
            app.check_changes()
            self.assertEqual(send.call_count,4)

    def test_unauthorized_and_invalid_targets(self):
        self.assertEqual(self.phone.post("/api/push",json=self.sub).status_code,401)
        self.activate()
        for endpoint in ["https://localhost/foo","https://fcm.googleapis.com.evil.org/test",
                         "https://fcm.googleapis.com@127.0.0.1/foo","http://web.push.apple.com/bar"]:
            res = self.phone.post("/api/push",json=dict(self.sub,endpoint=endpoint))
            self.assertEqual(res.status_code,400)
        self.sub["keys"]["auth"]="bad"
        self.assertEqual(self.phone.post("/api/push",json=self.sub).status_code,400)

    def test_revoked_or_expired(self):
        self.activate()
        with patch.object(push,"deliver") as send:
            device = app.devices[self.key]
            expires = device["until"]
            device["until"]=0
            app.deliver(self.key,self.sealed,{})
            device["until"]=expires
            app.revoke(device["id"])
            app.deliver(self.key,self.sealed,{})
            send.assert_not_called()

    def test_gone(self):
        self.activate()
        with patch.object(push,"deliver",return_value=410):
            self.assertEqual(self.phone.post("/api/push/test",json={}).status_code,502)
        self.assertFalse(self.phone.get("/api/push").json()["enabled"])

    def test_ntfy_topic_only_receives_status(self):
        self.activate()
        self.phone.post("/api/push/off",json={})
        res = self.phone.post("/api/direct/on",json={})
        link = res.json()["direct"]
        topic = link.split("/")[-1].split("?")[0]
        url = "/"+topic+"/json?poll=1&since=all"
        viewer = TestClient(app.phone, base_url=app.net.url)
        self.assertEqual(404,viewer.get("/invalid/json?poll=1").status_code)
        self.assertEqual(401,viewer.get("/api/sessions").status_code)
        app.check_changes()
        self.assertEqual("",viewer.get(url).text)
        self.row.update(status="failed")
        app.check_changes()
        app.check_changes()
        event = viewer.get(url).json()
        self.assertNotIn("private",str(event))
        self.assertIn("失败",event["title"])
        self.assertIn(self.sid,event["click"])
        self.assertEqual("",viewer.get(url.replace("all",event["id"])).text)
        self.assertNotIn(topic,str(app.state()))
        self.phone.post("/api/direct/off",json={})
        self.assertEqual(404,viewer.get(url).status_code)

    def test_fast_new_session(self):
        watch = push.Changes({})
        self.assertFalse(watch.scan(self.rows))
        self.row.update(start=int(time.time()),end=int(time.time()),turn="new")
        self.assertEqual(len(watch.scan(self.rows)),1)
        self.assertFalse(watch.scan(self.rows))
