#!/usr/bin/env python3
"""Frida MCP server untuk Termux (native, tanpa proot-distro).

Server MCP berbasis FastMCP (mcp SDK 1.x) yang mengekspos Frida sebagai
tool: enumerasi device/proses/aplikasi, spawn/resume/kill, eval JavaScript
satu-tembakan, sesi attach persisten + load file hook + RPC ke
`rpc.exports` milik script yang sedang termuat.

Batasan platform (bukan batas server ini): di Android non-root, sebuah
proses hanya bisa di-attach bila se-uid dengan proses Frida (mis. proses
Termux sendiri), aplikasi debuggable, atau aplikasi yang sudah ditanam
Frida Gadget. Aplikasi sistem lain butuh frida-server yang berjalan
sebagai root — pesan error Frida/Android diteruskan apa adanya.

Device yang didukung:
  local   frida.get_local_device()                          (default)
  usb     frida.get_usb_device()
  remote  DeviceManager.add_remote_device(address)         (default 127.0.0.1:27042)
  id      DeviceManager.get_device_by_id(device_id)

Modul `frida` adalah package resmi Termux (`pkg install frida-python`,
dengan perbaikan patchelf bila perlu — lihat install-termux.sh), bukan
wheel PyPI (PyPI tidak menyediakan wheel Android).
"""
import json
import os
import re
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from mcp.server.fastmcp import FastMCP

try:
    import frida
except Exception:  # ImportError / dlopen error di Termux yang belum ter-patchelf
    frida = None

mcp = FastMCP(
    "frida-termux",
    instructions=(
        "Frida dynamic instrumentation dari Termux native (tanpa proot). "
        "Pakai frida_status/list_* untuk melihat target, frida_eval untuk "
        "snipet sekali jalan, dan rangkai frida_open_session -> "
        "frida_session_load_file/eval/rpc -> frida_close_session untuk "
        "hook yang persisten. JS yang memakai send()/console.log "
        "pesannya dikembalikan sebagai messages."
    ),
)

_REMOTE_CACHE = {}
_IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_MAX_SCRIPT_BYTES = 1 << 20  # 1 MiB


def _require_frida():
    if frida is None:
        raise RuntimeError(
            "Modul frida tidak terpasang/tidak bisa dimuat. Di Termux: "
            "pkg install frida-python (installer proyek ini sudah "
            "menanganinya, termasuk perbaikan patchelf libpython).")
    return frida


def _jsonable(value):
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, bytes):
        return {"__bytes_len__": len(value)}
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_jsonable(v) for v in value]
    return str(value)


def _device_dict(dev):
    return _jsonable({"id": dev.id, "name": dev.name, "type": dev.type})


def _process_dict(proc):
    return _jsonable({
        "pid": proc.pid,
        "name": proc.name,
        "parameters": getattr(proc, "parameters", {}) or {},
    })


def _app_dict(app):
    return _jsonable({
        "identifier": app.identifier,
        "name": app.name,
        "pid": getattr(app, "pid", None),
        "parameters": getattr(app, "parameters", {}) or {},
    })


def _resolve_device(device="local", address=None, device_id=None, timeout=10):
    f = _require_frida()
    if device_id:
        mgr = f.get_device_manager()
        try:
            return mgr.get_device_by_id(device_id, timeout=timeout)
        except TypeError:
            return mgr.get_device_by_id(device_id)
    kind = (device or "local").lower()
    if kind == "local":
        return f.get_local_device()
    if kind == "usb":
        return f.get_usb_device(timeout=timeout)
    if kind == "remote":
        addr = address or "127.0.0.1:27042"
        if addr not in _REMOTE_CACHE:
            _REMOTE_CACHE[addr] = f.get_device_manager().add_remote_device(addr)
        return _REMOTE_CACHE[addr]
    raise ValueError(
        f"device tidak dikenal: {device!r} (pakai local|usb|remote, atau device_id)")


def _target_value(target):
    """Pid dikirim agen sebagai string numerik; lainnya nama/id aplikasi."""
    s = str(target)
    return int(s) if s.isdigit() else s


def _check_wait_ms(wait_ms):
    wait_ms = int(wait_ms)
    if wait_ms < 0 or wait_ms > 30_000:
        raise ValueError("wait_ms harus antara 0 dan 30000")
    return wait_ms


def _allowed_script_path(path_str):
    p = Path(path_str).expanduser().resolve()
    if p.suffix not in (".js", ".ts"):
        raise ValueError(f"hanya file .js/.ts yang boleh dimuat: {p}")
    if p.stat().st_size > _MAX_SCRIPT_BYTES:
        raise ValueError(f"file script terlalu besar (>1 MiB): {p}")
    roots = [Path.home().resolve(), Path.cwd().resolve()]
    sdcard = Path("/sdcard")
    if sdcard.exists():
        roots.append(sdcard)
    for extra in os.environ.get("FRIDA_MCP_ALLOW_DIRS", "").split(":"):
        if extra.strip():
            roots.append(Path(extra.strip()).expanduser().resolve())
    if not any(p == r or r in p.parents for r in roots):
        raise ValueError(
            f"path di luar direktori yang diizinkan ({', '.join(str(r) for r in roots)}): {p}")
    return p


@dataclass
class _SessionEntry:
    device: object
    session: object
    target: object
    pid: object = None
    hooks: list = field(default_factory=list)      # script yang tetap termuat
    messages: list = field(default_factory=list)   # semua pesan sejak attach
    lock: threading.Lock = field(default_factory=threading.Lock)


_SESSIONS = {}


def _make_script(entry, source, name=None):
    script = entry.session.create_script(source, name=name) if name else entry.session.create_script(source)

    def _handler(message, data):
        with entry.lock:
            entry.messages.append({
                "message": _jsonable(message),
                "data_len": len(data) if data else 0,
            })

    script.on("message", _handler)
    return script


def _run_script(entry, source, name=None, wait_ms=1500, keep=False):
    """Load script, tunggu, kembalikan pesan yang masuk dalam jendela tunggu."""
    wait_ms = _check_wait_ms(wait_ms)
    with entry.lock:
        start = len(entry.messages)
    script = _make_script(entry, source, name=name)
    script.load()
    if keep:
        with entry.lock:
            entry.hooks.append(script)
    if wait_ms:
        time.sleep(wait_ms / 1000.0)
    with entry.lock:
        fresh = entry.messages[start:]
    if not keep:
        try:
            script.unload()
        except Exception:
            pass
    return _jsonable(fresh)


def _get_session_entry(session_id):
    try:
        return _SESSIONS[session_id]
    except KeyError:
        raise ValueError(f"session_id tidak dikenal: {session_id}") from None


# --------------------------------------------------------------------------
# Tool: status & enumerasi
# --------------------------------------------------------------------------

@mcp.tool()
def frida_status(device: str = "local", address: str | None = None) -> dict:
    """Versi Frida (Python client), device terpilih, dan semua device terdaftar."""
    f = _require_frida()
    dev = _resolve_device(device=device, address=address)
    try:
        devices = [_device_dict(d) for d in f.get_device_manager().enumerate_devices()]
    except Exception:
        devices = []
    return {"frida_version": f.__version__, "device": _device_dict(dev), "devices": devices}


@mcp.tool()
def frida_list_devices() -> dict:
    """Daftar device yang dikenal Frida (id, name, type)."""
    f = _require_frida()
    return {"devices": [_device_dict(d) for d in f.get_device_manager().enumerate_devices()]}


@mcp.tool()
def frida_list_processes(device: str = "local", address: str | None = None,
                         device_id: str | None = None, scope: str = "full") -> dict:
    """Enumerasi proses pada device (scope: full|minimal bila didukung backend)."""
    dev = _resolve_device(device=device, address=address, device_id=device_id)
    try:
        procs = dev.enumerate_processes(scope=scope)
    except TypeError:
        procs = dev.enumerate_processes()
    return {"device": _device_dict(dev), "processes": [_process_dict(p) for p in procs]}


@mcp.tool()
def frida_list_applications(device: str = "local", address: str | None = None,
                            device_id: str | None = None) -> dict:
    """Enumerasi aplikasi terpasang pada device (identifier, name, pid)."""
    dev = _resolve_device(device=device, address=address, device_id=device_id)
    try:
        apps = dev.enumerate_applications()
    except TypeError:
        apps = dev.enumerate_applications(scope="full")
    return {"device": _device_dict(dev), "applications": [_app_dict(a) for a in apps]}


@mcp.tool()
def frida_find_process(device: str = "local", address: str | None = None,
                       device_id: str | None = None,
                       name: str | None = None, pid: int | None = None) -> dict:
    """Cari satu proses berdasarkan nama persis atau pid (salah satu wajib)."""
    if (name is None) == (pid is None):
        raise ValueError("isi tepat satu dari name / pid")
    dev = _resolve_device(device=device, address=address, device_id=device_id)
    if pid is not None:
        getter = getattr(dev, "get_process_by_pid", None)
        if getter is not None:
            return {"process": _process_dict(getter(pid))}
        for p in dev.enumerate_processes():
            if p.pid == pid:
                return {"process": _process_dict(p)}
        raise LookupError(f"pid tidak ditemukan: {pid}")
    procs = dev.enumerate_processes()
    for p in procs:
        if p.name == name:
            return {"process": _process_dict(p)}
    raise LookupError(f"proses tidak ditemukan: {name!r}")


# --------------------------------------------------------------------------
# Tool: siklus hidup proses
# --------------------------------------------------------------------------

@mcp.tool()
def frida_spawn(device: str = "local", address: str | None = None,
                device_id: str | None = None, program: str = "",
                argv: list | None = None, env: dict | None = None,
                resume: bool = True) -> dict:
    """Spawn program/aplikasi (device.spawn). Default langsung di-resume."""
    if not program:
        raise ValueError("program wajib diisi (identifier aplikasi atau path binary)")
    dev = _resolve_device(device=device, address=address, device_id=device_id)
    kwargs = {}
    if argv:
        kwargs["argv"] = argv
    if env:
        kwargs["envp"] = env
    pid = dev.spawn(program, **kwargs)
    resumed = False
    if resume:
        dev.resume(pid)
        resumed = True
    return {"pid": pid, "resumed": resumed, "device": _device_dict(dev)}


@mcp.tool()
def frida_resume(device: str = "local", address: str | None = None,
                 device_id: str | None = None, target: str = "") -> dict:
    """Resume proses/aplikasi yang sedang suspended (hasil spawn tanpa resume)."""
    dev = _resolve_device(device=device, address=address, device_id=device_id)
    dev.resume(_target_value(target))
    return {"resumed": str(target), "device": _device_dict(dev)}


@mcp.tool()
def frida_kill(device: str = "local", address: str | None = None,
               device_id: str | None = None, target: str = "") -> dict:
    """Kill proses berdasarkan pid/nama."""
    dev = _resolve_device(device=device, address=address, device_id=device_id)
    dev.kill(_target_value(target))
    return {"killed": str(target), "device": _device_dict(dev)}


# --------------------------------------------------------------------------
# Tool: eval satu-tembakan & sesi persisten
# --------------------------------------------------------------------------

@mcp.tool()
def frida_eval(device: str = "local", address: str | None = None,
               device_id: str | None = None, target: str = "",
               js: str = "", wait_ms: int = 1500) -> dict:
    """Attach ke target, jalankan JS sekali jalan, kembalikan pesannya, lalu detach.

    JS yang memakai send()/console.log akan pesannya terkumpul di
    `messages`. Target: pid (string angka), nama proses, atau identifier.
    """
    if not js.strip():
        raise ValueError("js wajib diisi")
    dev = _resolve_device(device=device, address=address, device_id=device_id)
    session = dev.attach(_target_value(target))
    entry = _SessionEntry(device=dev, session=session, target=target,
                          pid=getattr(session, "pid", None))
    try:
        messages = _run_script(entry, js, wait_ms=wait_ms, keep=False)
        return {"target": str(target), "pid": entry.pid, "messages": messages}
    finally:
        session.detach()


@mcp.tool()
def frida_open_session(device: str = "local", address: str | None = None,
                       device_id: str | None = None, target: str = "") -> dict:
    """Attach dan pertahankan sesi. Lanjutkan dengan frida_session_* lalu tutup."""
    dev = _resolve_device(device=device, address=address, device_id=device_id)
    session = dev.attach(_target_value(target))
    entry = _SessionEntry(device=dev, session=session, target=target,
                          pid=getattr(session, "pid", None))
    session_id = uuid.uuid4().hex
    _SESSIONS[session_id] = entry
    return {"session_id": session_id, "target": str(target), "pid": entry.pid,
            "device": _device_dict(dev)}


@mcp.tool()
def frida_session_eval(session_id: str = "", js: str = "", wait_ms: int = 1500) -> dict:
    """Jalankan snipet JS pada sesi yang terbuka (script di-unload setelahnya)."""
    if not js.strip():
        raise ValueError("js wajib diisi")
    entry = _get_session_entry(session_id)
    messages = _run_script(entry, js, wait_ms=wait_ms, keep=False)
    return {"session_id": session_id, "messages": messages}


@mcp.tool()
def frida_session_load_file(session_id: str = "", path: str = "",
                            wait_ms: int = 1000) -> dict:
    """Load file hook .js yang TETAP termuat sampai sesi ditutup.

    Path harus di bawah $HOME, direktori kerja, /sdcard, atau
    $FRIDA_MCP_ALLOW_DIRS (maks 1 MiB) — lihat docs/GADGET-ROOT.md.
    """
    entry = _get_session_entry(session_id)
    p = _allowed_script_path(path)
    source = p.read_text(encoding="utf-8", errors="strict")
    messages = _run_script(entry, source, name=p.name, wait_ms=wait_ms, keep=True)
    with entry.lock:
        hooks = len(entry.hooks)
    return {"session_id": session_id, "path": str(p), "hooks_loaded": hooks,
            "messages": messages}


@mcp.tool()
def frida_session_rpc(session_id: str = "", method: str = "",
                      args: list | None = None) -> dict:
    """Panggil rpc.exports.<method>(*args) dari script hook terakhir yang termuat."""
    if not _IDENT_RE.match(method or ""):
        raise ValueError(f"nama method RPC tidak valid: {method!r}")
    entry = _get_session_entry(session_id)
    with entry.lock:
        hooks = list(entry.hooks)
    if not hooks:
        raise RuntimeError("belum ada hook termuat; muat dulu dengan frida_session_load_file")
    script = hooks[-1]
    try:
        exported = script.list_exports_sync()
    except Exception:
        exported = []
    if exported and method not in exported:
        raise RuntimeError(f"method {method!r} tidak ada di rpc.exports (tersedia: {exported})")
    result = getattr(script.exports_sync, method)(*(args or []))
    return {"session_id": session_id, "method": method, "result": _jsonable(result)}


@mcp.tool()
def frida_close_session(session_id: str = "") -> dict:
    """Unload semua hook lalu detach sesi."""
    entry = _SESSIONS.pop(session_id, None)
    if entry is None:
        raise ValueError(f"session_id tidak dikenal: {session_id}")
    with entry.lock:
        hooks = list(entry.hooks)
    for script in reversed(hooks):
        try:
            script.unload()
        except Exception:
            pass
    entry.session.detach()
    return {"session_id": session_id, "hooks_unloaded": len(hooks), "detached": True}


def main():
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
