"""Web Push delivery and per-session event detection. No prompts or outputs in payloads."""
import base64
import json
import re
import threading
import time
from urllib.parse import urlsplit

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
import http_ece
import httpx
from py_vapid import Vapid

import desktop

EVENTS = {"done": "本轮任务已完成", "failed": "任务执行失败", "waiting": "任务需要处理"}
_key_lock = threading.Lock()


def encode(raw):
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def decode(raw):
    return base64.b64decode(raw + "=" * (-len(raw) % 4), altchars=b"-_", validate=True)


def signing_key(directory):
    path = directory / "vapid.bin"
    with _key_lock:
        if path.exists():
            raw = desktop.dpapi(path.read_bytes(), False)
            return serialization.load_der_private_key(raw, None)
        key = ec.generate_private_key(ec.SECP256R1())
        raw = key.private_bytes(serialization.Encoding.DER, serialization.PrivateFormat.PKCS8,
                                serialization.NoEncryption())
        directory.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_bytes(desktop.dpapi(raw, True))
        tmp.replace(path)
        return key


def public_key(directory):
    return encode(signing_key(directory).public_key().public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint))


def validate(subscription):
    # Only permit browser push providers. Never follow a redirect to a different service.
    endpoint = subscription["endpoint"]
    if not re.fullmatch(r"https://[a-z0-9.-]+/[!-~]+", endpoint) or "\\" in endpoint:
        raise ValueError("推送地址无效")
    parsed = urlsplit(endpoint)
    if parsed.fragment or not (
        parsed.hostname in {"fcm.googleapis.com", "web.push.apple.com",
                            "updates.push.services.mozilla.com", "push.services.mozilla.com"}
        or parsed.hostname.endswith((".notify.windows.com", ".push.apple.com"))
    ):
        raise ValueError("暂不支持此推送服务，请使用 Chrome、Edge、Firefox 或 Safari")
    keys = subscription["keys"]
    point = decode(keys["p256dh"])
    if len(point) != 65 or len(decode(keys["auth"])) != 16:
        raise ValueError("订阅密钥无效")
    ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), point)


def seal(subscription):
    return encode(desktop.dpapi(json.dumps(subscription).encode(), True))


def payload(row):
    return {"title": row["agent"]+" · "+EVENTS[row["status"]],
            "body": "点按查看会话进度", "session": row["id"]}


def deliver(directory, origin, sealed, notification):
    subscription = json.loads(desktop.dpapi(decode(sealed), False))
    validate(subscription)
    target = subscription["endpoint"]
    keys = subscription["keys"]
    data = http_ece.encrypt(
        json.dumps(notification, ensure_ascii=False).encode(),
        private_key=ec.generate_private_key(ec.SECP256R1()),
        dh=decode(keys["p256dh"]), auth_secret=decode(keys["auth"]), version="aes128gcm")
    # RFC 8292 permits an HTTPS application URL with a port in sub.
    signer = Vapid(signing_key(directory), conf={"no-strict": True})
    headers = signer.sign({"aud": "https://"+urlsplit(target).netloc, "sub": origin,
                           "exp": int(time.time())+3600})
    headers.update({"TTL": "1800", "Content-Encoding": "aes128gcm",
                    "Content-Type": "application/octet-stream", "Urgency": "high"})
    try:
        return httpx.post(target, content=data, headers=headers, timeout=8,
                          follow_redirects=False).status_code
    except httpx.HTTPError:
        return 0


class Changes:
    """A new subscription starts with a snapshot, including already-running tasks."""
    def __init__(self, rows):
        self.seen = {}
        self.since = int(time.time())
        self.scan(rows, baseline=True)

    def scan(self, rows, baseline=False):
        alerts = []
        for sid, row in rows.items():
            status = row["status"]
            turn = row.get("turn") or row["start"]
            prior = self.seen.get(sid)
            self.seen[sid] = (turn, status)
            if baseline or status not in EVENTS or prior == (turn, status):
                continue
            # Do not replay archived/restored or temporarily unreadable history.
            if prior is None and max(row["start"],row["end"]) < self.since:
                continue
            alerts.append(payload(row))
        return alerts
