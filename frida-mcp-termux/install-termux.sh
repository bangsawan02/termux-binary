#!/usr/bin/env bash
# ---------------------------------------------------------------------------
# frida-mcp-termux — Frida MCP server native di Termux (tanpa proot-distro).
#
# Yang dipasang:
#   pkg: python, uv, python-rpds-py, python-cryptography, patchelf,
#        frida-python (binding Python Frida RESMI Termux, dibangun dari
#        frida-core Android — inilah pengganti jalur proot+PyPI)
#   -> perbaikan patchelf _frida.abi3.so bila import gagal _Py_NoneStruct
#      (bug hulu termux-packages#29101: .so tidak membawa DT_NEEDED
#       libpython, di Bionic dlopen gagal; workaround diverifikasi publik)
#   -> pydantic-core untuk MCP: wheel lokal ./dist/ -> wheel paket saudara
#      ../fastmcp-collab-termux/dist/ (repo termux-binary) -> raw repo ini
#      -> release CI bd-loser -> extra-index Android -> build maturin
#   -> uv pip install mcp[cli]==1.30.0 + pydantic==2.13.5 (ter-pin, FastMCP)
#   -> (opsional) frida-server Android arm64 resmi, versi sama dengan
#      frida-python terpasang, diunduh dari release frida/frida
#
# Non-root & tanpa proot: tanpa root, attach hanya bisa ke proses se-uid
# (termasuk Termux sendiri), aplikasi debuggable, atau APK yang ditanam
# Frida Gadget. Lihat docs/GADGET-ROOT.md. Server ini TIDAK membuat
# batasan itu hilang — ia hanya mengekspos Frida sebagai tool MCP.
#
# Pakai:
#   bash install-termux.sh
#   SKIP_FRIDA_SERVER=1 bash install-termux.sh        # jangan unduh frida-server
#   DOWNLOAD_FRIDA_GADGET=1 bash install-termux.sh    # sekalian libfrida-gadget.so
#   CARGO_BUILD_JOBS=1 bash install-termux.sh         # HP kecil (jalur source build)
# ---------------------------------------------------------------------------
set -euo pipefail

say()  { printf '\033[1;36m==>\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33m[!]\033[0m %s\n' "$*" >&2; }
die()  { printf '\033[1;31m[x]\033[0m %s\n' "$*" >&2; exit 1; }

PX="${PREFIX:-/data/data/com.termux/files/usr}"
INSTALL_DIR="${FRIDA_MCP_DIR:-$HOME/.local/share/frida-mcp-termux}"
JOBS="${CARGO_BUILD_JOBS:-2}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)"

# --- versi ter-pin -----------------------------------------------------------
MCP_VERSION="${MCP_VERSION:-1.30.0}"
PYDANTIC_VERSION="${PYDANTIC_VERSION:-2.13.5}"
PDC_VERSION="${PDC_VERSION:-2.46.5}"
COLAB_WHEEL_NAME="pydantic_core-${PDC_VERSION}-cp314-cp314-android_24_arm64_v8a.whl"
COLAB_WHEEL_SHA256="02caf3f590f8837e1b54a2e9d428d637c5744eb687cd97e1fe80db36980aec07"
COLAB_RAW_URL="https://raw.githubusercontent.com/bangsawan02/termux-binary/main/fastmcp-collab-termux/dist/${COLAB_WHEEL_NAME}"

# --- sanity ------------------------------------------------------------------
if [ -z "${FASTMCP_COLLAB_FORCE:-}" ] && [ ! -x "$PX/bin/pkg" ]; then
  die "Script ini menargetkan Termux native (PREFIX=$PX tidak ditemukan) — sengaja tanpa proot-distro. Jalankan di Termux."
fi
if ! command -v python3 >/dev/null 2>&1 && [ -z "${FASTMCP_COLLAB_FORCE:-}" ]; then
  say "python3 belum ada - memasang dulu"
  pkg update -y >/dev/null
  pkg install -y python >/dev/null
fi
command -v python3 >/dev/null 2>&1 || die "python3 tidak ditemukan; pkg install python"

# --- 1. paket dasar + Frida resmi Termux --------------------------------------
if [ -z "${FASTMCP_COLLAB_FORCE:-}" ]; then
  say "Memasang paket dasar (python, uv, rpds-py, cryptography, patchelf)"
  pkg update -y >/dev/null
  pkg install -y python python-pip uv python-rpds-py python-cryptography \
    patchelf curl git unzip tar xz-utils >/dev/null

  say "Memasang Frida Python resmi Termux (pkg frida-python, native Android — bukan proot)"
  if ! pkg install -y frida-python >/dev/null 2>&1; then
    warn "pkg frida-python gagal — mencoba paket utama frida"
    pkg install -y frida >/dev/null 2>&1 || \
      die "Frida Python tidak tersedia via pkg. Alternatif manual: lihat docs/GADGET-ROOT.md (wheel custom pihak ketiga tidak dipasang otomatis demi keamanan rantai pasok)."
  fi
fi
command -v uv >/dev/null || die "uv tidak ditemukan (pkg install uv)"

# --- 2. perbaiki import frida (patchelf bila kena bug _Py_NoneStruct) ----------
PYVER="$(python3 -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')"
PY_TAG="cp$(python3 -c 'import sys; print(f"{sys.version_info.major}{sys.version_info.minor}")')"

fix_frida_import() {
  local errfile="$INSTALL_DIR/.frida-import.err" so libpy=""
  mkdir -p "$INSTALL_DIR"
  if python3 -c "import frida" 2>"$errfile"; then
    say "import frida OK ($(python3 -c 'import frida; print(frida.__version__)'))"
    return 0
  fi
  warn "import frida gagal:"
  sed 's/^/    /' "$errfile" >&2 || true
  so="$(ls "$PX/lib/python${PYVER}/site-packages/frida/_frida"*.so 2>/dev/null | head -1 || true)"
  [ -n "$so" ] && [ -f "$so" ] || die "file _frida*.so tidak ditemukan di site-packages; frida-python pkg mungkin rusak — pkg reinstall frida-python"
  # Nama libpython yang benar-benar ada di $PREFIX/lib.
  if [ -e "$PX/lib/libpython${PYVER}.so" ]; then libpy="libpython${PYVER}.so";
  elif [ -e "$PX/lib/libpython${PYVER}.so.1.0" ]; then libpy="libpython${PYVER}.so.1.0";
  else libpy="libpython${PYVER}.so"; fi
  say "Menerapkan workaround patchelf (termux-packages#29101): --add-needed $libpy $so"
  [ -f "$so.bak" ] || cp -p "$so" "$so.bak"
  if patchelf --print-needed "$so" | grep -qx "$libpy"; then
    say "$libpy sudah ada di DT_NEEDED"
  else
    patchelf --add-needed "$libpy" "$so"
  fi
  if python3 -c "import frida" 2>"$errfile"; then
    say "import frida OK setelah patchelf ($(python3 -c 'import frida; print(frida.__version__)'))"
  else
    warn "Masih gagal setelah patchelf — mengembalikan salinan .bak"
    cp -p "$so.bak" "$so" || true
    sed 's/^/    /' "$errfile" >&2 || true
    die "Import frida tetap gagal. Di Android 16 ada bug hulu terpisah (frida#3545, crash saat invokasi hook) yang tidak bisa diperbaiki dari sini — lihat docs/GADGET-ROOT.md."
  fi
}
fix_frida_import
FRIDA_VER="$(python3 -c 'import frida; print(frida.__version__)')"

# Manifest pip (untuk uninstall). frida dari pkg sengaja tidak dicatat di sini.
MANIFEST="$INSTALL_DIR/installed-packages.txt"
LIST_PKGS='from importlib.metadata import distributions
print("\n".join(sorted((d.metadata["Name"] or "").lower() for d in distributions() if d.metadata["Name"])))'
rm -f "$INSTALL_DIR/.after.txt"
if [ ! -f "$MANIFEST" ]; then
  say "Mencatat daftar paket Python awal (untuk uninstall)"
  python3 -c "$LIST_PKGS" > "$INSTALL_DIR/.before.txt" 2>/dev/null || true
fi

# --- 3. pydantic-core (untuk MCP) — pakai ulang wheel paket saudara -------------
wheel_matches() {
  case "$1" in
    pydantic_core-"$PDC_VERSION"-"$PY_TAG"-"$PY_TAG"-android*_arm64_v8a.whl) return 0 ;;
    *) return 1 ;;
  esac
}
pdc_ok() {
  python3 -c "import pydantic_core,sys; sys.exit(0 if pydantic_core.__version__=='$PDC_VERSION' else 1)" 2>/dev/null
}
sha256_of() {
  if command -v sha256sum >/dev/null 2>&1; then sha256sum "$1" | awk '{print $1}';
  else python3 -c 'import hashlib,sys; print(hashlib.sha256(open(sys.argv[1],"rb").read()).hexdigest())' "$1"; fi
}

if pdc_ok; then
  say "pydantic-core $PDC_VERSION sudah terpasang - dilewati"
else
  WHEEL=""
  # a) dist lokal proyek ini, lalu dist paket saudara fastmcp-collab-termux
  for cand in ${COLAB_MCP_LOCAL_WHEEL:-} \
      "$SCRIPT_DIR/dist/pydantic_core-$PDC_VERSION-$PY_TAG-$PY_TAG-android_24_arm64_v8a.whl" \
      "$SCRIPT_DIR/../fastmcp-collab-termux/dist/pydantic_core-$PDC_VERSION-$PY_TAG-$PY_TAG-android_24_arm64_v8a.whl"; do
    if [ -n "$cand" ] && [ -f "$cand" ]; then WHEEL="$cand"; break; fi
  done
  # b) raw GitHub repo termux-binary (wheel yang sama, checksum ter-pin di atas)
  if [ -z "$WHEEL" ] && [ "$PY_TAG" = "cp314" ]; then
    DL="$(mktemp -d)"
    if curl -fsSL "$COLAB_RAW_URL" -o "$DL/$COLAB_WHEEL_NAME" 2>/dev/null; then
      if [ "$(sha256_of "$DL/$COLAB_WHEEL_NAME")" = "$COLAB_WHEEL_SHA256" ]; then
        WHEEL="$DL/$COLAB_WHEEL_NAME"
        say "Wheel pydantic-core terunduh dari repo termux-binary (SHA-256 cocok)"
      else
        warn "Checksum wheel dari repo tidak cocok dengan pin — tidak dipakai"
      fi
    fi
  fi
  # c) extra-index Android (Eutalix), gagal tidak fatal
  INDEX_INSTALLED=""
  if [ -z "$WHEEL" ]; then
    say "Mencoba extra-index Android untuk pydantic-core==$PDC_VERSION ..."
    if uv pip install --system --extra-index-url \
         "https://eutalix.github.io/android-pydantic-core/" \
         "pydantic-core==$PDC_VERSION" >/dev/null 2>&1 && pdc_ok; then
      INDEX_INSTALLED=1
      say "pydantic-core $PDC_VERSION terpasang lewat extra-index"
    else
      warn "Extra-index tidak cocok — lanjut ke build dari source"
    fi
  fi

  if [ -n "$INDEX_INSTALLED" ]; then
    :
  elif [ -n "$WHEEL" ] && wheel_matches "$(basename "$WHEEL")"; then
    say "Memasang wheel pydantic-core: $WHEEL"
    uv pip install --system "$WHEEL"
  else
    say "Build pydantic-core dari source (maturin, ~10-25 menit)"
    pkg install -y rust clang cmake make binutils >/dev/null
    MATURIN="$(command -v maturin || true)"
    [ -z "$MATURIN" ] && [ -x "$HOME/.cargo/bin/maturin" ] && MATURIN="$HOME/.cargo/bin/maturin"
    if [ -z "$MATURIN" ]; then
      CARGO_BUILD_JOBS="$JOBS" cargo install maturin --locked
      MATURIN="$HOME/.cargo/bin/maturin"
    fi
    WORK="$(mktemp -d)"
    trap 'rm -rf "$WORK"' EXIT
    SRC_URL="$(curl -fsSL "https://pypi.org/pypi/pydantic-core/$PDC_VERSION/json" | python3 -c \
      'import json,sys; d=json.load(sys.stdin); print(next(u["url"] for u in d["urls"] if u["packagetype"]=="sdist"))')"
    curl -fsSL "$SRC_URL" -o "$WORK/pydantic_core.tar.gz"
    tar xzf "$WORK/pydantic_core.tar.gz" -C "$WORK"
    (
      cd "$WORK"/pydantic[-_]core-"$PDC_VERSION"
      export CARGO_BUILD_JOBS="$JOBS"
      export CARGO_PROFILE_RELEASE_LTO=thin
      export CARGO_PROFILE_RELEASE_CODEGEN_UNITS=16
      export CARGO_PROFILE_RELEASE_STRIP=true
      export ANDROID_API_LEVEL="${ANDROID_API_LEVEL:-24}"
      "$MATURIN" build --release --out "$WORK/dist" -i python3
    )
    uv pip install --system "$WORK"/dist/pydantic_core-*.whl
    trap - EXIT
    rm -rf "$WORK"
  fi
  if [ -n "${DL:-}" ]; then rm -rf "$DL"; fi
  python3 -c "import pydantic_core; print('pydantic-core', pydantic_core.__version__)"
fi

# --- 4. stack MCP (tanpa frida dari pip!) -------------------------------------
say "Memasang mcp[cli]==$MCP_VERSION + pydantic==$PYDANTIC_VERSION (frida tetap dari pkg Termux)"
uv pip install --system "mcp[cli]==$MCP_VERSION" "pydantic==$PYDANTIC_VERSION"

if [ ! -f "$MANIFEST" ] && [ -s "$INSTALL_DIR/.before.txt" ]; then
  python3 -c "$LIST_PKGS" > "$INSTALL_DIR/.after.txt" 2>/dev/null || true
  comm -13 "$INSTALL_DIR/.before.txt" "$INSTALL_DIR/.after.txt" > "$MANIFEST"
  rm -f "$INSTALL_DIR/.before.txt" "$INSTALL_DIR/.after.txt"
  say "Manifest uninstall ditulis: $(wc -l < "$MANIFEST") paket"
fi

# --- 5. frida-server & gadget resmi (versi sama dengan frida-python) ----------
download_frida_asset() {  # asset_name dest
  local name="$1" dest="$2" url="https://github.com/frida/frida/releases/download/${FRIDA_VER}/$1"
  say "Mengunduh $name (Frida $FRIDA_VER) ..."
  curl -fsSL "$url" -o "$dest" || { warn "gagal mengunduh $name (non-fatal)"; return 1; }
  # Verifikasi digest aset dari metadata release bila tersedia.
  local want
  want="$(curl -fsSL "https://api.github.com/repos/frida/frida/releases/tags/${FRIDA_VER}" 2>/dev/null | python3 -c '
    import json,sys
    try: d=json.load(sys.stdin)
    except Exception: sys.exit(0)
    for a in d.get("assets",[]):
        if a.get("name")==sys.argv[1] and a.get("digest"):
            print(a["digest"].split(":",1)[-1]); break
  ' "$name" || true)"
  if [ -n "$want" ]; then
    if [ "$(sha256_of "$dest")" = "$want" ]; then say "SHA-256 $name cocok dengan release resmi";
    else warn "SHA-256 $name TIDAK cocok dengan digest release — file dibuang"; rm -f "$dest"; return 1; fi
  else
    warn "Release tidak menyediakan digest untuk $name — checksum dilewati"
  fi
}

if [ -z "${SKIP_FRIDA_SERVER:-}" ]; then
  if download_frida_asset "frida-server-${FRIDA_VER}-android-arm64.xz" "$INSTALL_DIR/frida-server.xz"; then
    xz -dkf "$INSTALL_DIR/frida-server.xz" || true
    chmod +x "$INSTALL_DIR/frida-server" || true
    say "frida-server terpasang di $INSTALL_DIR/frida-server (tidak dijalankan otomatis)"
  fi
fi
if [ -n "${DOWNLOAD_FRIDA_GADGET:-}" ]; then
  if download_frida_asset "frida-gadget-${FRIDA_VER}-android-arm64.so.xz" "$INSTALL_DIR/libfrida-gadget.so.xz"; then
    xz -dkf "$INSTALL_DIR/libfrida-gadget.so.xz" || true
    say "Frida Gadget terpasang di $INSTALL_DIR/libfrida-gadget.so (untuk APK yang dipatch manual)"
  fi
fi

# --- 6. launcher ----------------------------------------------------------------
say "Menyalin launcher ke $INSTALL_DIR"
mkdir -p "$INSTALL_DIR/examples"
for f in frida_mcp.py check_local.py; do
  cp "$SCRIPT_DIR/scripts/$f" "$INSTALL_DIR/$f"; chmod +x "$INSTALL_DIR/$f"
done
cp "$SCRIPT_DIR/scripts/run_frida_server.sh" "$INSTALL_DIR/run_frida_server.sh"
chmod +x "$INSTALL_DIR/run_frida_server.sh"
cp "$SCRIPT_DIR/examples/hello.js" "$INSTALL_DIR/examples/hello.js"

say "Smoke test protokol MCP (tanpa device eksternal) ..."
python3 "$SCRIPT_DIR/scripts/check_local.py" --timeout 60 \
  || warn "check_local gagal — lihat output di atas (di Android 16 Frida invokasi bisa crash, bug hulu frida#3545)"

printf '\n\033[1;32mInstall selesai.\033[0m\n'
cat <<EOF

Langkah berikutnya
------------------
1) (Opsional) Jalankan frida-server lokal di loopback — hanya untuk
   proses se-uid/debuggable; TANPA root tidak bisa menyentuh aplikasi
   sistem lain. Untuk aplikasi arbitrary tanpa root pakai Gadget
   (lihat docs/GADGET-ROOT.md):

     bash $INSTALL_DIR/run_frida_server.sh

2) Arahkan klien MCP ke server ini:

     command: python3
     args:    $INSTALL_DIR/frida_mcp.py

   Contoh OpenCode: examples/opencode.json
   Contoh hook JS:  examples/hello.js

3) Urutan pakai khas: frida_status -> frida_list_processes ->
   frida_eval (atau frida_open_session + frida_session_load_file).

Python: $PYVER | Frida: $FRIDA_VER | MCP: $MCP_VERSION (FastMCP 1.x)
EOF
