import hashlib
import io
from pathlib import Path
import tarfile
import tempfile
import unittest
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

import app
import components as c


class ComponentTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.manager = c.Manager()
        for name, value in (("CACHE",self.root/"cache"), ("OFFLINE",self.root/"offline"), ("manager",self.manager)):
            p = patch.object(c,name,value)
            p.start()
            self.addCleanup(p.stop)
        self.client = TestClient(app.admin,base_url="http://127.0.0.1:8765",headers={
            "origin":"http://127.0.0.1:8765","x-pocket":"1"})
        self.client.cookies.set("pocket_local",app.desktop_token)

    def test_desktop_controls(self):
        self.assertEqual(self.client.get("/api/components").status_code,200)
        self.assertEqual(self.client.get("/api/components/qr/ios").headers["content-type"],"image/png")
        self.assertEqual(self.client.get("/api/components/qr/other").status_code,422)
        for data in ({"action":"invalid"},{"action":"speech","url":"other"}):
            self.assertEqual(self.client.post("/api/components",json=data).status_code,422)
        self.manager.report(busy=True)
        self.assertEqual(self.client.post("/api/components",json={"action":"speech"}).status_code,409)
        self.assertFalse(any(r.path=="/api/components" for r in app.phone.routes))
        self.assertEqual(TestClient(app.admin,base_url="http://127.0.0.1:8765").get("/api/components").status_code,401)

    def test_verified_download_and_cache(self):
        item = c.Package("1.0.0","https://example.org/example.apk",hashlib.sha256(b"ok").hexdigest())
        def stream(*args,**kw):
            from contextlib import nullcontext
            return nullcontext(httpx.Response(200,content=b"ok",request=httpx.Request("GET",item.url)))
        with patch.object(c.httpx,"stream",side_effect=stream) as fetch:
            target = c.download(item,self.manager.report)
            self.assertEqual(target.read_bytes(),b"ok")
            self.assertEqual(target,c.download(item,self.manager.report))
            fetch.assert_called_once()
        target.write_bytes(b"bad")
        self.assertIsNone(c.cached(item))
        self.manager.apks["ntfy"]=item
        with self.assertRaises(app.HTTPException):
            app.phone_package("ntfy")
        target.write_bytes(b"ok")
        self.assertEqual(app.phone_package("ntfy").path,target)

    def test_corrupt_package_cannot_install(self):
        from contextlib import nullcontext
        item=c.BUNDLED["tailscale"]
        def bad(*args,**kwargs):
            return nullcontext(httpx.Response(200,content=b"bad",request=httpx.Request("GET",item.url)))
        with patch.object(c.httpx,"stream",side_effect=bad) as fetch, patch.object(c.time,"sleep"), \
                patch.object(c,"installed_tailscale",return_value=None),patch.object(c,"verify_msi") as verify:
            self.manager.run("tailscale")
            self.assertEqual(fetch.call_count,3)
            self.assertEqual(self.manager.status()["failed"],["tailscale"])
            verify.assert_not_called()
            self.assertIsNone(c.cached(item))

    def test_downloaded_metadata(self):
        data = '{"tag_name":"v1.25.2","assets":[{"name":"ntfy-1.25.2-fdroid-release.apk","digest":"sha256:'+"b"*64+'"}]}'
        with patch.object(c,"read_url",return_value=data):
            self.assertEqual(c.latest("ntfy").sha,"b"*64)
        with patch.object(c,"read_url",side_effect=['{"APKsVersion":"1.106.7"}',"a"*64]):
            self.assertEqual(c.latest("android").url,c.TS+"tailscale-android-universal-1.106.7.apk")
        with patch.object(c,"read_url",return_value='{"version":"other","sha256":"bad"}'):
            with self.assertRaises(ValueError):
                c.latest("speech")
        def check(key):
            if key=="ntfy":
                raise ValueError()
            return c.BUNDLED["speech"]
        with patch.object(c,"latest",side_effect=check):
            self.manager.run("check")
            self.assertEqual(self.manager.status()["failedChecks"],["ntfy"])
            self.assertIn("speech",self.manager.status()["updates"])

    def test_recommended_skips_present_and_continues_after_failure(self):
        with patch.object(c,"installed_tailscale",return_value=None),patch.object(c.dictation,"available",return_value=False), \
                patch.dict(c.os.environ,{"POCKET_SPEECH":""}),patch.object(self.manager,"install",side_effect=[OSError(),None]) as install:
            self.manager.run("recommended")
            self.assertEqual(install.call_count,2)
            self.assertEqual(self.manager.status()["failed"],["tailscale"])
        with patch.object(c,"installed_tailscale",return_value="found"),patch.object(c.dictation,"available",return_value=True), \
                patch.object(self.manager,"install") as install:
            self.manager.run("recommended")
            install.assert_not_called()

    def test_model_export_extracts_only_weights_and_tokens(self):
        item=c.BUNDLED["speech"]
        file=self.root/item.filename
        with tarfile.open(file,"w:bz2") as z:
            for name in ("test_wavs/0.wav","tokens.txt","model.int8.onnx"):
                entry=tarfile.TarInfo(item.filename.removesuffix(".tar.bz2")+"/"+name)
                entry.size=1
                z.addfile(entry,io.BytesIO(b"x"))
        with patch.object(c.paths,"DATA",self.root),patch.dict(c.os.environ,{"POCKET_SPEECH":""}), \
                patch.object(c.dictation,"activate") as activate:
            activate.side_effect=lambda stage,v:self.assertEqual({p.name for p in stage.iterdir()},{"tokens.txt","model.int8.onnx"})
            c.install_model(file,item)
            activate.assert_called_once()
