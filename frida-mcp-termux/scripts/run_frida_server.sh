#!/usr/bin/env bash
# Jalankan frida-server resmi (yang diunduh installer, versi sama dengan
# frida-python terpasang) di loopback saja.
#
# Tanpa root, server ini hanya bisa menyentuh proses se-uid dengan Termux
# (termasuk Termux sendiri) dan aplikasi yang memang bisa di-spawn/di-attach
# oleh pengguna tersebut. Untuk aplikasi sistem arbitrary butuh root
# (di luar cakupan paket ini) atau Frida Gadget di dalam APK target —
# lihat docs/GADGET-ROOT.md.
set -euo pipefail

INSTALL_DIR="${FRIDA_MCP_DIR:-$HOME/.local/share/frida-mcp-termux}"
SERVER="$INSTALL_DIR/frida-server"

if [ ! -x "$SERVER" ]; then
  echo "[x] frida-server tidak ditemukan di $SERVER" >&2
  echo "    Pasang dulu (atau ulangi) dengan: bash install-termux.sh" >&2
  echo "    Lewati unduhan server dengan SKIP_FRIDA_SERVER=1 bila sudah punya." >&2
  exit 1
fi

echo "Menjalankan $SERVER di 127.0.0.1:27042 (Ctrl-C untuk berhenti)" >&2
exec "$SERVER" -l 127.0.0.1:27042 "$@"
