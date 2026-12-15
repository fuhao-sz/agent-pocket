"""Explicit network listeners. The admin API only exists on the loopback UI."""
import datetime
import ctypes
import ipaddress
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import tempfile
import threading
import time

import uvicorn
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

from agents import HIDDEN

LOCAL_PORT = 8765
PROXY_PORT = 8766
LAN_PORT = 8767
TS_PORT = 8443


def private_ip():
    for addr in socket.gethostbyname_ex(socket.gethostname())[2]:
        ip = ipaddress.ip_address(addr)
        if ip.is_private and not ip.is_loopback and not ip.is_link_local:
            return addr
    raise ValueError("没有检测到局域网地址")


def certificate(ip, directory):
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Agent Pocket")])
    now = datetime.datetime.now(datetime.UTC)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
            .public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now-datetime.timedelta(minutes=5))
            .not_valid_after(now+datetime.timedelta(days=30))
            .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address(ip))]), False)
            .sign(key, hashes.SHA256()))
    pem, pk = Path(directory)/"cert.pem", Path(directory)/"key.pem"
    pem.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    pk.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                     serialization.NoEncryption()))
    return str(pem), str(pk), cert.fingerprint(hashes.SHA256()).hex(":").upper()


def config(app, host, port, **opts):
    return uvicorn.Config(app, host=host, port=port, proxy_headers=False, access_log=False,
                          log_level="error", server_header=False, ws="none", **opts)


def service_cli():
    if os.name=="nt":
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,r"SYSTEM\CurrentControlSet\Services\Tailscale") as key:
                command=winreg.QueryValueEx(key,"ImagePath")[0]
            path=os.path.expandvars(command).strip('"').split('"')[0]
            if Path(path).name.lower()=="tailscaled.exe":
                return Path(path).with_name("tailscale.exe")
        except OSError:
            pass


def tailscale():
    for file in [os.getenv("POCKET_TAILSCALE"),shutil.which("tailscale.exe"),
                 Path(os.environ.get("ProgramFiles",r"C:\Program Files"))/"Tailscale/tailscale.exe",
                 service_cli(),Path("D:/Tailscale/tailscale.exe"),Path("D:/Program Files/Tailscale/tailscale.exe")]:
        if file and Path(file).is_file():
            return str(file)
    raise ValueError("未找到 Tailscale，请先安装并登录")


def ts_json(*params):
    run = subprocess.run([tailscale(), *params], capture_output=True, encoding="utf-8",
                         errors="replace", timeout=10, creationflags=HIDDEN)
    try:
        return json.loads(run.stdout)
    except ValueError:
        raise ValueError("无法连接 Tailscale，请检查电脑登录状态") from None


def serving():
    state = ts_json("serve", "status", "--json") or {}
    return any(str(TS_PORT) in (cfg.get("TCP") or {})
               for cfg in [state, *(state.get("Foreground") or {}).values()])


def supervise(process):
    """Closing the console must also take down its foreground Tailscale proxy."""
    if os.name != "nt":
        return None
    import ctypes.wintypes as w
    lib = ctypes.WinDLL("kernel32", use_last_error=True)
    lib.CreateJobObjectW.restype = w.HANDLE
    job = w.HANDLE(lib.CreateJobObjectW(None, None))
    # JOBOBJECT_BASIC_LIMIT_INFORMATION, 64-bit Windows
    class Limits(ctypes.Structure):
        _fields_ = [("processTime", ctypes.c_longlong), ("jobTime", ctypes.c_longlong),
                    ("flags", w.DWORD), ("minimum", ctypes.c_size_t), ("maximum", ctypes.c_size_t),
                    ("processes", w.DWORD), ("affinity", ctypes.c_size_t), ("priority", w.DWORD),
                    ("scheduling", w.DWORD)]
    class Extended(ctypes.Structure):
        _fields_ = [("basic", Limits), ("io", ctypes.c_ulonglong * 6),
                    ("memory", ctypes.c_size_t * 4)]
    info = Extended()
    info.basic.flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    if not (job and lib.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info))
            and lib.AssignProcessToJobObject(job, w.HANDLE(int(process._handle)))):
        error = ctypes.WinError(ctypes.get_last_error())
        if job:
            lib.CloseHandle(job)
        raise error
    return job


class Network:
    def __init__(self, app):
        self.app = app
        self.server = self.process = self.job = None
        self.url = self.fingerprint = ""
        self.lock = threading.RLock()
        self.want_remote=False
        self.retry_after=0

    def stop(self):
        self.url = ""
        if self.job:
            ctypes.windll.kernel32.CloseHandle(self.job)
            self.job = None
        if self.process and self.process.poll() is None:
            self.process.terminate()
            self.process.wait(timeout=5)
        if self.server:
            self.server.should_exit = True
            self.thread.join(3)
        self.server = self.process = None
        self.url = self.fingerprint = ""

    def listen(self, host, port, **ssl):
        self.server = uvicorn.Server(config(self.app, host, port, **ssl))
        self.thread = threading.Thread(target=self.server.run, daemon=True)
        self.thread.start()
        for _ in range(100):
            if self.server.started:
                return
            if not self.thread.is_alive():
                break
            time.sleep(.03)
        raise ValueError("手机端口无法启动，请检查是否被占用")

    def maintain(self):
        # Tailscale may be starting up or reconnecting after sleep. Only restore
        # a requested private listener, never a disabled or LAN-only listener.
        with self.lock:
            if not self.want_remote or time.monotonic()<self.retry_after:
                return
            if self.process and self.process.poll() is None and self.url:
                return
            self.start("remote")

    def start(self, mode):
        with self.lock:
            self.want_remote=mode=="remote"
            self.retry_after=time.monotonic()+30
            self.stop()
            try:
                if mode == "lan":
                    ip = private_ip()
                    with tempfile.TemporaryDirectory() as tmp:
                        cert, key, self.fingerprint = certificate(ip, tmp)
                        self.listen(ip, LAN_PORT, ssl_certfile=cert, ssl_keyfile=key)
                    self.url = f"https://{ip}:{LAN_PORT}"
                elif mode == "remote":
                    status = ts_json("status", "--json")
                    if status.get("BackendState") != "Running":
                        raise ValueError("请先在这台电脑上登录并连接 Tailscale")
                    dns = status["Self"]["DNSName"].rstrip(".")
                    if not dns.endswith(".ts.net"):
                        raise ValueError("请先在 Tailscale 启用 MagicDNS 和 HTTPS")
                    if serving():
                        raise ValueError("Tailscale 8443 端口已被占用，未覆盖现有服务")
                    self.listen("127.0.0.1", PROXY_PORT)
                    self.process = subprocess.Popen(
                        [tailscale(), "serve", f"--https={TS_PORT}", f"http://127.0.0.1:{PROXY_PORT}"],
                        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                        creationflags=HIDDEN)
                    self.job = supervise(self.process)
                    for _ in range(12):
                        time.sleep(.5)
                        if self.process.poll() is not None:
                            break
                        if serving():
                            self.url = f"https://{dns}:{TS_PORT}"
                            return
                    raise ValueError("请在 Tailscale 管理页启用 HTTPS 和 Serve 后重试")
                elif mode != "off":
                    raise ValueError("连接模式无效")
            except Exception:
                self.stop()
                raise
