#!/data/data/com.termux/files/usr/bin/bash
# Diadaptasi dari bd-loser/colab-mcp-termux (MIT, Copyright (c) 2026 bd-loser)
# — lihat NOTICE. Perubahan di proyek ini: preflight check_local.py dulu.
#
# Allocate a free Colab T4 and print its GPU name. Proves the whole chain:
# OAuth token -> runtime allocation -> Jupyter kernel -> code execution.
# Run the no-GPU protocol smoke test first (scripts/check_local.py),
# then this script (needs the one-time OAuth from scripts/colab-auth.sh).
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)"
INSTALL_DIR="${FASTMCP_COLLAB_DIR:-$HOME/.local/share/fastmcp-collab-termux}"

echo "== preflight: protokol MCP lokal (tanpa GPU/auth) =="
python3 "$SCRIPT_DIR/check_local.py" --launcher dns --timeout 60

WRAPPER="$INSTALL_DIR/colab_mcp_dns.py"
[ -f "$WRAPPER" ] || WRAPPER="$SCRIPT_DIR/colab_mcp_dns.py"

echo "== GPU: alokasi T4 gratis di Colab =="
python3 - "$WRAPPER" <<'PY'
import importlib.util, sys
spec = importlib.util.spec_from_file_location("dns_wrap", sys.argv[1])
dns = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dns)
dns.install()

from mcp_server_colab_exec.server import colab_execute
code = (
    "import sys, torch\n"
    "print('python', sys.version.split()[0])\n"
    "print('torch', torch.__version__)\n"
    "print('cuda', torch.cuda.is_available())\n"
    "print('gpu', torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'none')"
)
print(colab_execute(code, accelerator="T4", timeout=300))
PY
