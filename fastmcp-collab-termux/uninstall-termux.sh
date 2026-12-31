#!/usr/bin/env bash
# ---------------------------------------------------------------------------
# Lepas instalasi fastmcp-collab-termux dari Termux.
#
# Dihapus:
#   - paket Python yang tercatat di manifest install (installed-packages.txt);
#     bila manifest tidak ada, dipakai daftar paket curated stack ini
#   - launcher + folder instalasi
#
# Dipertahankan secara default:
#   - ~/.config/colab-exec (token OAuth + sesi) -> hapus dengan --purge
#   - paket Termux bersama (python-rpds-py, python-cryptography)
#   - toolchain build (rust/clang/cmake/maturin) -> hapus dengan --toolchain
#
# Pakai: bash uninstall-termux.sh [--purge] [--toolchain]
# Pola manifest/launcher mengikuti repo acuan MIT bd-loser/colab-mcp-termux
# (lihat NOTICE).
# ---------------------------------------------------------------------------
set -euo pipefail

say()  { printf '\033[1;36m==>\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33m[!]\033[0m %s\n' "$*" >&2; }

PX="${PREFIX:-/data/data/com.termux/files/usr}"
INSTALL_DIR="${FASTMCP_COLLAB_DIR:-$HOME/.local/share/fastmcp-collab-termux}"
MANIFEST="$INSTALL_DIR/installed-packages.txt"

PURGE=0
TOOLCHAIN=0
for arg in "$@"; do
  case "$arg" in
    --purge) PURGE=1 ;;
    --toolchain) TOOLCHAIN=1 ;;
    *) warn "Opsi tidak dikenal: $arg (diabaikan)" ;;
  esac
done

[ -x "$PX/bin/pkg" ] || { echo "Script ini menargetkan Termux (PREFIX=$PX tidak ditemukan)." >&2; exit 1; }

# --- 1. paket Python ----------------------------------------------------------
if ! command -v uv >/dev/null 2>&1; then
  warn "uv tidak ditemukan; paket Python tidak bisa dilepas otomatis (pkg install uv)."
elif [ -f "$MANIFEST" ]; then
  say "Melepas $(wc -l < "$MANIFEST") paket sesuai manifest install"
  while read -r pkg; do
    [ -z "$pkg" ] && continue
    uv pip uninstall --system "$pkg" >/dev/null 2>&1 \
      || warn "tidak terpasang (dilewati): $pkg"
  done < "$MANIFEST"
else
  say "Manifest tidak ada - memakai daftar paket stack ini"
  for pkg in mcp-server-colab-exec mcp mcp-types pydantic pydantic-core \
             pydantic-settings annotated-types annotated-doc \
             typing-inspection sse-starlette python-multipart \
             websocket-client google-auth google-auth-oauthlib pyasn1 \
             pyasn1-modules pyjwt requests-oauthlib oauthlib starlette \
             uvicorn httpx-sse truststore; do
    uv pip uninstall --system "$pkg" >/dev/null 2>&1 || true
  done
  warn "Paket bersama dengan tool lain (anyio, httpx, h11, httpcore, rich,"
  warn "typer, jsonschema, requests, ...) dipertahankan. Hapus manual"
  warn "hanya bila tidak ada tool lain yang memakainya."
fi

# --- 2. launcher ----------------------------------------------------------------
say "Menghapus launcher dari $INSTALL_DIR"
rm -rf "$INSTALL_DIR"

# --- 3. kredensial (opsional) ---------------------------------------------------
if [ "$PURGE" = 1 ]; then
  say "Menghapus ~/.config/colab-exec (token, sesi, snapshot env)"
  rm -rf "$HOME/.config/colab-exec"
elif [ -e "$HOME/.config/colab-exec" ]; then
  warn "Dipertahankan ~/.config/colab-exec (token OAuth tersimpan - agar tidak perlu consent ulang)."
  warn "Jalankan dengan --purge untuk menghapusnya."
fi

# --- 4. toolchain (opsional) -----------------------------------------------------
if [ "$TOOLCHAIN" = 1 ]; then
  say "Menghapus toolchain build (rust, clang, cmake, make, binutils, maturin)"
  pkg uninstall -y rust clang cmake make binutils >/dev/null 2>&1 || true
  rm -f "$HOME/.cargo/bin/maturin"
  rmdir "$HOME/.cargo/bin" "$HOME/.cargo" 2>/dev/null || true
fi

printf '\n\033[1;32mUninstall selesai.\033[0m\n'
warn "Paket Termux bersama dipertahankan: python-rpds-py, python-cryptography (pkg)."
