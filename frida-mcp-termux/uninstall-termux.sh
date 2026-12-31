#!/usr/bin/env bash
# Lepas instalasi frida-mcp-termux dari Termux.
#
# Dihapus: paket Python dari manifest install (uv pip uninstall),
# launcher + frida-server/gadget hasil unduhan di INSTALL_DIR.
# Dipertahankan default: paket pkg Termux — termasuk frida-python
# (pakai --with-frida untuk ikut melepasnya) dan python-rpds-py /
# python-cryptography bersama.
#
# Bila _frida.abi3.so pernah ter-patchelf dan salinan .bak-nya ada,
# file asli dikembalikan dulu sebelum paket (opsional) dilepas.
#
# Pakai: bash uninstall-termux.sh [--with-frida]
set -euo pipefail

say()  { printf '\033[1;36m==>\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33m[!]\033[0m %s\n' "$*" >&2; }

PX="${PREFIX:-/data/data/com.termux/files/usr}"
INSTALL_DIR="${FRIDA_MCP_DIR:-$HOME/.local/share/frida-mcp-termux}"
MANIFEST="$INSTALL_DIR/installed-packages.txt"

WITH_FRIDA=0
for arg in "$@"; do
  case "$arg" in
    --with-frida) WITH_FRIDA=1 ;;
    *) warn "Opsi tidak dikenal: $arg (diabaikan)" ;;
  esac
done

[ -x "$PX/bin/pkg" ] || { echo "Script ini menargetkan Termux (PREFIX=$PX tidak ditemukan)." >&2; exit 1; }

# Kembalikan _frida.abi3.so asli bila installer pernah menambah DT_NEEDED.
PYVER="$(python3 -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")' 2>/dev/null || true)"
if [ -n "$PYVER" ]; then
  for so in "$PX/lib/python${PYVER}/site-packages/frida/_frida"*.so; do
    if [ -f "$so.bak" ]; then
      say "Mengembalikan $so dari salinan .bak"
      cp -p "$so.bak" "$so" || true
    fi
  done
fi

if ! command -v uv >/dev/null 2>&1; then
  warn "uv tidak ditemukan; paket Python tidak dilepas otomatis (pkg install uv)."
elif [ -f "$MANIFEST" ]; then
  say "Melepas $(wc -l < "$MANIFEST") paket sesuai manifest install"
  while read -r pkg; do
    [ -z "$pkg" ] && continue
    uv pip uninstall --system "$pkg" >/dev/null 2>&1 \
      || warn "tidak terpasang (dilewati): $pkg"
  done < "$MANIFEST"
else
  say "Manifest tidak ada - memakai daftar paket stack MCP ini"
  for pkg in mcp mcp-types pydantic pydantic-core pydantic-settings \
             annotated-types annotated-doc typing-inspection sse-starlette \
             python-multipart starlette uvicorn httpx-sse; do
    uv pip uninstall --system "$pkg" >/dev/null 2>&1 || true
  done
fi

say "Menghapus launcher & binary hasil unduhan dari $INSTALL_DIR"
rm -rf "$INSTALL_DIR"

if [ "$WITH_FRIDA" = 1 ]; then
  say "Melepas paket Frida Termux (frida-python)"
  pkg uninstall -y frida-python >/dev/null 2>&1 || true
else
  warn "Dipertahankan: pkg frida-python (+ CLI frida-*) — pakai --with-frida untuk melepas."
fi

printf '\n\033[1;32mUninstall selesai.\033[0m\n'
