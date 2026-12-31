#!/usr/bin/env python3
"""Smoke test lokal TANPA autentikasi Google dan TANPA GPU.

Menjalankan launcher sebagai subprocess MCP (stdio), melakukan handshake
`initialize`, lalu memanggil `tools/list` dan memeriksa tool yang
diharapkan. Ini membuktikan: dependensi terpasang, FastMCP 1.x cocok,
patch DNS tidak merusak startup, dan server menjawab protokol MCP.

Pemakaian:
  python3 scripts/check_local.py                 # launcher persistent
  python3 scripts/check_local.py --launcher dns  # server upstream polos
  python3 scripts/check_local.py --timeout 60

Exit code 0 = lolos, 1 = gagal. Eksekusi kode di Colab (butuh OAuth)
tidak diuji di sini — untuk itu jalankan scripts/verify.sh di Termux
setelah `bash scripts/colab-auth.sh`.
"""
import argparse
import asyncio
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))

EXPECT = {
    "dns": {"must_have": {"colab_execute"}, "min_tools": 3},
    "persistent": {
        "must_have": {"colab_execute", "colab_kernel_reset", "colab_kernel_new"},
        "min_tools": 20,
    },
}


async def _check(launcher_path: str, kind: str, timeout: float) -> list:
    from mcp import ClientSession
    from mcp.client.stdio import StdioServerParameters, stdio_client

    params = StdioServerParameters(
        command=sys.executable,
        args=[launcher_path],
        env={**os.environ, "PYTHONUNBUFFERED": "1"},
    )
    names = []

    async def _run():
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                tools = await session.list_tools()
                return [t.name for t in tools.tools]

    names = await asyncio.wait_for(_run(), timeout=timeout)
    exp = EXPECT[kind]
    missing = exp["must_have"] - set(names)
    if missing:
        raise AssertionError(f"tool wajib hilang: {sorted(missing)}")
    if len(names) < exp["min_tools"]:
        raise AssertionError(
            f"jumlah tool {len(names)} < minimum {exp['min_tools']}")
    return names


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--launcher", choices=sorted(EXPECT), default="persistent")
    ap.add_argument("--timeout", type=float, default=30.0)
    args = ap.parse_args()

    fname = "colab_mcp_dns.py" if args.launcher == "dns" else "colab_persistent.py"
    launcher = os.path.join(HERE, fname)
    if not os.path.isfile(launcher):
        print(f"[FAIL] launcher tidak ditemukan: {launcher}", file=sys.stderr)
        return 1
    try:
        names = asyncio.run(_check(launcher, args.launcher, args.timeout))
    except Exception as exc:  # handshake gagal / timeout / tool hilang
        print(f"[FAIL] {args.launcher}: {type(exc).__name__}: {exc}",
              file=sys.stderr)
        return 1
    print(f"[OK] launcher={args.launcher} tools={len(names)}")
    for n in sorted(names):
        print(f"  - {n}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
