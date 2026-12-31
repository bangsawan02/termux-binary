"""Mock test server Frida MCP (scripts/frida_mcp.py).

Modul `frida` diganti fake in-memory: tidak ada injeksi agent sungguhan,
tidak butuh device/root/GPU. Yang diuji adalah logika server: resolusi
device, serialisasi enumerasi, siklus spawn/resume/kill, eval satu jalan,
sesi persisten (eval/load_file/RPC/close), dan penjaga path file hook.

Jalankan:  python3 tests/test_frida_mcp.py
"""
import os
import re
import sys
import tempfile
import unittest
from types import SimpleNamespace

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "scripts"))
import frida_mcp as srv


class FakeExports:
    def __getattr__(self, name):
        def call(*args):
            if name == "ping":
                return "pong"
            if name == "add":
                return sum(args)
            return f"called:{name}:{args!r}"
        return call


class FakeScript:
    def __init__(self, source):
        self.source = source
        self.handlers = {}
        self.loaded = False
        self.unloaded = False
        self.exports_sync = FakeExports()

    def on(self, event, cb):
        self.handlers[event] = cb

    def load(self):
        self.loaded = True
        cb = self.handlers.get("message")
        if cb:
            m = re.search(r"""send\(["']([^"']+)["']\)""", self.source)
            payload = m.group(1) if m else "loaded"
            cb({"type": "send", "payload": payload}, None)

    def unload(self):
        self.unloaded = True
        self.loaded = False

    def list_exports_sync(self):
        if "rpc.exports" in self.source and "ping" in self.source:
            return ["ping"]
        return []


class FakeSession:
    def __init__(self, pid):
        self.pid = pid
        self.scripts = []
        self.detached = False

    def create_script(self, source, name=None):
        s = FakeScript(source)
        s.name = name
        self.scripts.append(s)
        return s

    def detach(self):
        self.detached = True


def fake_process(pid, name):
    return SimpleNamespace(pid=pid, name=name, parameters={})


def fake_app(identifier, name, pid=None):
    return SimpleNamespace(identifier=identifier, name=name, pid=pid, parameters={})


class FakeDevice:
    def __init__(self, did, name, dtype):
        self.id = did
        self.name = name
        self.type = dtype
        self.processes = [fake_process(111, "com.termux"), fake_process(222, "sleepy")]
        self.apps = [fake_app("com.termux", "Termux", 111)]
        self.attached = []
        self.sessions = []
        self.spawned = []
        self.resumed = []
        self.killed = []
        self._next_pid = 9000

    def attach(self, target, **kw):
        self.attached.append(target)
        pid = target if isinstance(target, int) else 4242
        s = FakeSession(pid)
        self.sessions.append(s)
        return s

    def spawn(self, program, **kw):
        self._next_pid += 1
        self.spawned.append((program, kw))
        return self._next_pid

    def resume(self, target):
        self.resumed.append(target)

    def kill(self, target):
        self.killed.append(target)

    def enumerate_processes(self, **kw):
        return list(self.processes)

    def enumerate_applications(self, **kw):
        return list(self.apps)

    def get_process_by_name(self, name):
        for p in self.processes:
            if p.name == name:
                return p
        raise LookupError(name)

    def get_process_by_pid(self, pid):
        for p in self.processes:
            if p.pid == pid:
                return p
        raise LookupError(pid)


class FakeManager:
    def __init__(self, local, usb):
        self._local = local
        self._usb = usb
        self.added_remote = []

    def enumerate_devices(self):
        return [self._local, self._usb]

    def get_local_device(self):
        return self._local

    def get_usb_device(self, timeout=0):
        return self._usb

    def add_remote_device(self, address):
        self.added_remote.append(address)
        return FakeDevice(address, "Remote: " + address, "remote")

    def get_device_by_id(self, did, timeout=0):
        for d in (self._local, self._usb):
            if d.id == did:
                return d
        raise LookupError(did)


class FakeFrida:
    __version__ = "17.32.3-fake"

    def __init__(self):
        self.local = FakeDevice("local", "Local System", "local")
        self.usb = FakeDevice("usb-id", "Pixel", "usb")
        self.manager = FakeManager(self.local, self.usb)

    def get_local_device(self):
        return self.local

    def get_usb_device(self, timeout=0):
        return self.usb

    def get_device_manager(self):
        return self.manager

    def enumerate_devices(self):
        return self.manager.enumerate_devices()


class TestFridaMcp(unittest.TestCase):
    def setUp(self):
        self._real_frida = srv.frida
        self.fake = FakeFrida()
        srv.frida = self.fake
        srv._SESSIONS.clear()
        srv._REMOTE_CACHE.clear()
        self._tmpdir = tempfile.mkdtemp(prefix="frida-mcp-test-")
        os.environ["FRIDA_MCP_ALLOW_DIRS"] = self._tmpdir

    def tearDown(self):
        srv.frida = self._real_frida
        srv._SESSIONS.clear()
        srv._REMOTE_CACHE.clear()
        os.environ.pop("FRIDA_MCP_ALLOW_DIRS", None)
        for name in os.listdir(self._tmpdir):
            os.unlink(os.path.join(self._tmpdir, name))
        os.rmdir(self._tmpdir)

    def _write(self, name, content):
        p = os.path.join(self._tmpdir, name)
        with open(p, "w", encoding="utf-8") as f:
            f.write(content)
        return p

    # -- device & status -----------------------------------------------------
    def test_status_and_list_devices(self):
        st = srv.frida_status()
        self.assertEqual(st["frida_version"], "17.32.3-fake")
        self.assertEqual(st["device"]["id"], "local")
        self.assertEqual(len(st["devices"]), 2)
        listed = srv.frida_list_devices()
        self.assertEqual([d["id"] for d in listed["devices"]], ["local", "usb-id"])

    def test_remote_device_is_cached(self):
        a = srv._resolve_device(device="remote", address="127.0.0.1:27042")
        b = srv._resolve_device(device="remote", address="127.0.0.1:27042")
        self.assertIs(a, b)
        self.assertEqual(self.fake.manager.added_remote, ["127.0.0.1:27042"])

    def test_unknown_device_rejected(self):
        with self.assertRaises(ValueError):
            srv._resolve_device(device="bluetooth")

    def test_missing_frida_module_gives_hint(self):
        srv.frida = None
        with self.assertRaises(RuntimeError):
            srv.frida_list_devices()

    # -- enumerasi ------------------------------------------------------------
    def test_list_processes_and_applications(self):
        out = srv.frida_list_processes()
        self.assertEqual([p["pid"] for p in out["processes"]], [111, 222])
        apps = srv.frida_list_applications()
        self.assertEqual(apps["applications"][0]["identifier"], "com.termux")

    def test_find_process_by_pid_and_name(self):
        self.assertEqual(srv.frida_find_process(pid=222)["process"]["name"], "sleepy")
        self.assertEqual(srv.frida_find_process(name="com.termux")["process"]["pid"], 111)
        with self.assertRaises(ValueError):
            srv.frida_find_process(name="x", pid=1)
        with self.assertRaises(LookupError):
            srv.frida_find_process(pid=999)

    # -- siklus hidup ----------------------------------------------------------
    def test_spawn_resume_and_kill(self):
        out = srv.frida_spawn(program="com.example.app", resume=True)
        self.assertTrue(out["resumed"])
        self.assertEqual(self.fake.local.resumed, [out["pid"]])
        out2 = srv.frida_spawn(program="com.example.app", resume=False)
        self.assertFalse(out2["resumed"])
        with self.assertRaises(ValueError):
            srv.frida_spawn(program="")
        srv.frida_resume(target=str(out2["pid"]))
        self.assertEqual(self.fake.local.resumed[-1], out2["pid"])  # int, bukan str
        srv.frida_kill(target="111")
        self.assertEqual(self.fake.local.killed, [111])

    # -- eval satu-tembakan ------------------------------------------------------
    def test_eval_oneshot_detaches(self):
        out = srv.frida_eval(target="111", js="send('hello-frida')", wait_ms=0)
        self.assertEqual(out["messages"][0]["message"]["payload"], "hello-frida")
        self.assertEqual(self.fake.local.attached, [111])  # pid dikonversi ke int
        sess = self.fake.local.sessions[-1]
        self.assertTrue(sess.detached)
        self.assertTrue(sess.scripts[0].unloaded)

    # -- sesi persisten ------------------------------------------------------------
    def test_session_flow_eval_load_rpc_close(self):
        opened = srv.frida_open_session(target="com.termux")
        sid = opened["session_id"]
        self.assertEqual(opened["pid"], 4242)

        ev = srv.frida_session_eval(sid, "send('in-session')", wait_ms=0)
        self.assertEqual(ev["messages"][0]["message"]["payload"], "in-session")

        path = self._write("hook.js",
                           "rpc.exports = { ping: function(){ return 'pong'; } };\n"
                           "send('hook-loaded');\n")
        loaded = srv.frida_session_load_file(sid, path, wait_ms=0)
        self.assertEqual(loaded["hooks_loaded"], 1)
        self.assertEqual(loaded["messages"][0]["message"]["payload"], "hook-loaded")

        rpc = srv.frida_session_rpc(sid, "ping")
        self.assertEqual(rpc["result"], "pong")
        with self.assertRaises(RuntimeError):
            srv.frida_session_rpc(sid, "nope")
        with self.assertRaises(ValueError):
            srv.frida_session_rpc(sid, "../escape")

        closed = srv.frida_close_session(sid)
        self.assertTrue(closed["detached"])
        sess = self.fake.local.sessions[-1]
        self.assertTrue(sess.detached)
        hook = [s for s in sess.scripts if getattr(s, "name", None) == "hook.js"][0]
        self.assertTrue(hook.unloaded)
        with self.assertRaises(ValueError):
            srv.frida_close_session(sid)

    def test_load_file_guards(self):
        opened = srv.frida_open_session(target="111")
        sid = opened["session_id"]
        # suffix salah
        txt = self._write("hook.txt", "send(1)")
        with self.assertRaises(ValueError):
            srv.frida_session_load_file(sid, txt, wait_ms=0)
        # di luar allowlist (tanpa env allowlist)
        outside_dir = tempfile.mkdtemp(prefix="frida-outside-")
        try:
            outside = os.path.join(outside_dir, "evil.js")
            with open(outside, "w", encoding="utf-8") as f:
                f.write("send('x')")
            old = os.environ.pop("FRIDA_MCP_ALLOW_DIRS", None)
            try:
                with self.assertRaises(ValueError):
                    srv.frida_session_load_file(sid, outside, wait_ms=0)
            finally:
                if old is not None:
                    os.environ["FRIDA_MCP_ALLOW_DIRS"] = old
        finally:
            os.unlink(outside)
            os.rmdir(outside_dir)


if __name__ == "__main__":
    unittest.main(verbosity=2)
