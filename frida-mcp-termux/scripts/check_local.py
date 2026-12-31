#!/usr/bin/env python3
"""Smoke test lokal TANPA device eksternal/root.

Menjalankan frida_mcp.py sebagai subprocess MCP (stdio): handshake
`initialize`, `tools/list` (wajib berisi tool inti Frida), lalu panggilan
`frida_status` sebagai pemeriksaan lunak — di Linux/macOS biasa panggilan
itu menjawab device lokal sungguhan; di Termux non-root tanpa server yang
berjalan ia boleh gagal dengan pesan Frida, dan itu dicatat sebagai WARN
bukan gagal total (kecuali --strict).

Pemakaian:
  python3 scripts/check_local.py
  python3 scripts/check_local.py --strict --timeout 60
"""
import argparse
import asyncio
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.join(HERE, "frida_mcp.py")

MUST_HAVE = {
    "frida_status", "frida_list_devices", "frida_list_processes",
    "frida_list_applications", "frida_find_process", "frida_spawn",
    "frida_resume", "frida_kill", "frida_eval", "frida_open_session",
    "frida_session_eval", "frida_session_load_file", "frida_session_rpc",
    "frida_close_session",
}


async def _run(timeout: float, strict: bool) -> int:
    from mcp import ClientSession
    from mcp.client.stdio import StdioServerParameters, stdio_client

    params = StdioServerParameters(
        command=sys.executable, args=[SERVER],
        env={**os.environ, "PYTHONUNBUFFERED": "1"})

    async def _go():
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                tools = await session.list_tools()
                names = [t.name for t in tools.tools]
                status_note = None
                try:
                    res = await session.call_tool("frida_status", {})
                    status_note = ("ok" if not res.isError else
                                   f"tool error: {res.content}")
                except Exception as exc:  # device lokal tak tersedia (Termux polos)
                    status_note = f"tidak terjawab: {type(exc).__name__}: {exc}"
                return names, status_note, res.isError if "res" in dir() else False

    names, status_note, status_error = await asyncio.wait_for(_go(), timeout=timeout)
    missing = MUST_HAVE - set(names)
    if missing:
        print(f"[FAIL] tool hilang: {sorted(missing)}", file=sys.stderr)
        return 1
    print(f"[OK] tools={len(names)}: {', '.join(sorted(names))}")
    if status_error:
        print(f"[WARN] frida_status: {status_note}")
        if strict:
            return 1
    else:
        print(f"[OK] frida_status: {status_note}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--timeout", type=float, default=30.0)
    ap.add_argument("--strict", action="store_true",
                    help="gagal bila frida_status tidak menjawab sukses")
    args = ap.parse_args()
    if not os.path.isfile(SERVER):
        print(f"[FAIL] server tidak ditemukan: {SERVER}", file=sys.stderr)
        return 1
    try:
        return asyncio.run(_run(args.timeout, args.strict))
    except Exception as exc:
        print(f"[FAIL] {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
