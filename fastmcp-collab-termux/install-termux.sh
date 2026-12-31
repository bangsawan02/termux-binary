#!/usr/bin/env bash
# ---------------------------------------------------------------------------
# fastmcp-collab-termux — Google Colab GPU MCP (FastMCP) di Termux/Android.
#
# Paket ini memasang server upstream `mcp-server-colab-exec` (yang memakai
# FastMCP dari `mcp` SDK 1.x) plus launcher khusus Termux:
#   - colab_mcp_dns.py       server upstream polos + perbaikan DNS Android
#   - colab_persistent.py    runtime Colab tetap hangat antar panggilan
#                            (26 tool; kernel tidak dilepas tiap eksekusi)
#   - colab_cli_bionic.py    CLI tanpa klien MCP (auth/run/push/dll.)
#
# Rantai install (idempotent, aman diulang):
#   pkg python/uv/rpds-py/cryptography
#   -> pydantic-core: wheel lokal ./dist/ -> wheel release CI (bd-loser)
#      -> extra-index Android -> build dari source pakai maturin (lambat)
#   -> uv pip install mcp-server-colab-exec + mcp[cli] (ter-pin, lihat bawah)
#   -> salin launcher ke ~/.local/share/fastmcp-collab-termux/
#
# Versi di-pin agar tidak drift (pola yg sama dipakai repo acuan MIT
# bd-loser/colab-mcp-termux; lihat NOTICE). Alasan pin:
#   - mcp 2.x menghapus FastMCP -> server upstream crash; pakai mcp 1.30.0
#   - pydantic 2.13.5 mewajibkan pydantic-core 2.46.5; untuk kombinasi ini
#     tersedia wheel Android prebuilt (cp314/android_24_arm64_v8a) di
#     release CI repo acuan. Python Termux lain jatuh ke build source.
#
# Pemakaian (di Termux):
#   bash install-termux.sh
#   CARGO_BUILD_JOBS=1 bash install-termux.sh        # HP RAM kecil
#   PDC_VERSION=... PYDANTIC_VERSION=... bash install-termux.sh
#   COLAB_MCP_LOCAL_WHEEL=drive/pydantic_core-*.whl bash install-termux.sh
#   FASTMCP_COLLAB_WHEEL_REPO=owner/repo bash install-termux.sh
#
# Tidak butuh root. Teruji untuk pola Termux aarch64; di luar Termux
# script menolak jalan kecuali FASTMCP_COLLAB_FORCE=1 (untuk CI container).
# ---------------------------------------------------------------------------
set -euo pipefail

say()  { printf '\033[1;36m==>\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33m[!]\033[0m %s\n' "$*"; }
die()  { printf '\033[1;31m[x]\033[0m %s\n' "$*" >&2; exit 1; }

PX="${PREFIX:-/data/data/com.termux/files/usr}"
INSTALL_DIR="${FASTMCP_COLLAB_DIR:-$HOME/.local/share/fastmcp-collab-termux}"
JOBS="${CARGO_BUILD_JOBS:-2}"
WHEEL_REPO="${FASTMCP_COLLAB_WHEEL_REPO:-bd-loser/colab-mcp-termux}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)"

# --- versi ter-pin (override lewat env bila perlu) --------------------------
MCP_VERSION="${MCP_VERSION:-1.30.0}"
PYDANTIC_VERSION="${PYDANTIC_VERSION:-2.13.5}"
PDC_VERSION="${PDC_VERSION:-2.46.5}"
COLAB_EXEC_VERSION="${COLAB_EXEC_VERSION:-0.1.0}"

# --- sanity -----------------------------------------------------------------
if [ -z "${FASTMCP_COLLAB_FORCE:-}" ] && [ ! -x "$PX/bin/pkg" ]; then
  die "Script ini menargetkan Termux (PREFIX=$PX tidak ditemukan). Jalankan di Termux, atau set FASTMCP_COLLAB_FORCE=1 khusus CI."
fi

if ! command -v python3 >/dev/null 2>&1 && [ -z "${FASTMCP_COLLAB_FORCE:-}" ]; then
  say "python3 belum ada - memasang dulu (bootstrap Termux baru)"
  pkg update -y >/dev/null
  pkg install -y python >/dev/null
fi
command -v python3 >/dev/null 2>&1 || die "python3 tidak ditemukan; jalankan: pkg install python"

# --- 1. paket dasar Termux ---------------------------------------------------
if [ -z "${FASTMCP_COLLAB_FORCE:-}" ]; then
  say "Memasang paket dasar (python, uv, rpds-py, cryptography)"
  pkg update -y >/dev/null
  pkg install -y python python-pip uv python-rpds-py python-cryptography \
    curl git unzip tar >/dev/null
fi
command -v uv >/dev/null || die "uv tidak ditemukan setelah instalasi (pkg install uv)"

# Catat daftar paket Python sebelum install (untuk uninstall-termux.sh).
# Hanya install pertama yang menulis manifest; re-run bersifat idempotent.
MANIFEST="$INSTALL_DIR/installed-packages.txt"
LIST_PKGS='from importlib.metadata import distributions
print("\n".join(sorted((d.metadata["Name"] or "").lower() for d in distributions() if d.metadata["Name"])))'
mkdir -p "$INSTALL_DIR"
rm -f "$INSTALL_DIR/.after.txt"
if [ ! -f "$MANIFEST" ]; then
  say "Mencatat daftar paket Python awal (untuk uninstall)"
  python3 -c "$LIST_PKGS" > "$INSTALL_DIR/.before.txt" 2>/dev/null || true
fi

# --- 2. pydantic-core (Rust) sesuai versi yang di-pin ------------------------
say "pydantic $PYDANTIC_VERSION membutuhkan pydantic-core $PDC_VERSION; mcp==$MCP_VERSION"

PY_TAG="$(python3 -c 'import sys; v=sys.version_info; print(f"cp{v.major}{v.minor}")' 2>/dev/null || true)"

wheel_matches() {
  case "$1" in
    pydantic_core-"$PDC_VERSION"-"$PY_TAG"-"$PY_TAG"-android*_arm64_v8a.whl) return 0 ;;
    *) return 1 ;;
  esac
}

pdc_ok() {
  python3 -c "import pydantic_core,sys; sys.exit(0 if pydantic_core.__version__=='$PDC_VERSION' else 1)" 2>/dev/null
}

# Verifikasi wheel terhadap checksums.txt release (bila ada). Ketidakcocokan
# checksum bersifat fatal; tidak adanya file checksum hanya peringatan.
verify_checksum() {  # dir file sums_url
  local dir="$1" file="$2" sums_url="$3" want got
  if ! curl -fsSL "$sums_url" -o "$dir/checksums.txt"; then
    warn "Release tidak menyediakan checksums.txt; verifikasi dilewati"
    return 0
  fi
  want="$(awk -v f="$file" '$2 == f {print $1}' "$dir/checksums.txt")"
  if [ -z "$want" ]; then
    warn "checksums.txt tidak punya entri untuk $file; verifikasi dilewati"
    return 0
  fi
  if command -v sha256sum >/dev/null 2>&1; then
    got="$(cd "$dir" && sha256sum "$file" | awk '{print $1}')"
  else
    got="$(cd "$dir" && python3 -c \
      'import hashlib,sys; print(hashlib.sha256(open(sys.argv[1],"rb").read()).hexdigest())' \
      "$file")"
  fi
  if [ "$want" != "$got" ]; then
    die "Checksum tidak cocok untuk $file (want $want, got $got) - berhenti"
  fi
  return 0
}

if pdc_ok; then
  say "pydantic-core $PDC_VERSION sudah terpasang - dilewati"
else
  WHEEL=""
  DL=""
  # a) wheel lokal (parameter env atau ./dist/)
  for cand in ${COLAB_MCP_LOCAL_WHEEL:-} dist/pydantic_core-*.whl; do
    if [ -n "$cand" ] && [ -f "$cand" ] && wheel_matches "$(basename "$cand")"; then
      WHEEL="$cand"; break
    fi
  done

  # b) wheel prebuilt dari release CI repo acuan (jalur cepat ~16 dtk
  #    di HP vs 15-40 menit build Rust dari source).
  if [ -z "$WHEEL" ] && [ -n "$PY_TAG" ] && [ -z "${COLAB_MCP_NO_REMOTE_WHEEL:-}" ]; then
    WHEEL_URL="$(curl -fsSL "https://api.github.com/repos/$WHEEL_REPO/releases/latest" 2>/dev/null | python3 -c '
      import json, sys
      want, tag = sys.argv[1], sys.argv[2]
      try:
          assets = json.load(sys.stdin).get("assets", [])
      except Exception:
          assets = []
      for a in assets:
          n = a["name"]
          if (n.startswith("pydantic_core-" + want + "-")
                  and ("-" + tag + "-" + tag + "-") in n
                  and "android" in n and "arm64_v8a" in n):
              print(a["browser_download_url"])
              break
    ' "$PDC_VERSION" "$PY_TAG" || true)"
    if [ -n "$WHEEL_URL" ]; then
      DL="$(mktemp -d)"
      WHEEL_NAME="$(basename "$WHEEL_URL")"
      if curl -fsSL "$WHEEL_URL" -o "$DL/$WHEEL_NAME" \
         && wheel_matches "$WHEEL_NAME" \
         && verify_checksum "$DL" "$WHEEL_NAME" "${WHEEL_URL%/*}/checksums.txt"; then
        WHEEL="$DL/$WHEEL_NAME"
        say "Wheel prebuilt terunduh: $WHEEL_NAME (checksum terverifikasi)"
      fi
    fi
  fi

  # c) extra-index Android (Eutalix) — dicoba sekali, gagal tidak fatal.
  INDEX_INSTALLED=""
  if [ -z "$WHEEL" ] && [ -z "${COLAB_MCP_NO_REMOTE_WHEEL:-}" ]; then
    say "Mencoba extra-index Android untuk pydantic-core==$PDC_VERSION ..."
    if uv pip install --system --extra-index-url \
         "https://eutalix.github.io/android-pydantic-core/" \
         "pydantic-core==$PDC_VERSION" >/dev/null 2>&1 && pdc_ok; then
      INDEX_INSTALLED=1
      say "pydantic-core $PDC_VERSION terpasang lewat extra-index Android"
    else
      warn "Extra-index tidak menyediakan versi/tag yang cocok - lanjut ke tahap berikutnya"
    fi
  fi

  if [ -n "$INDEX_INSTALLED" ]; then
    : # sudah terpasang di cabang (c)
  elif [ -n "$WHEEL" ]; then
    say "Memasang wheel pydantic-core prebuilt (jalur cepat)"
    uv pip install --system "$WHEEL"
  else
    # d) build dari source: rust + maturin (15-40 menit di HP, boros RAM).
    say "Tidak ada wheel prebuilt untuk pydantic-core $PDC_VERSION ($PY_TAG) - build dari source"
    say "Memasang toolchain (rust, clang, cmake)"
    pkg install -y rust clang cmake make binutils >/dev/null

    MATURIN="$(command -v maturin || true)"
    [ -z "$MATURIN" ] && [ -x "$HOME/.cargo/bin/maturin" ] && MATURIN="$HOME/.cargo/bin/maturin"
    if [ -z "$MATURIN" ]; then
      say "Build maturin dari source (langkah panjang: ~5-20 menit)"
      CARGO_BUILD_JOBS="$JOBS" cargo install maturin --locked
      MATURIN="$HOME/.cargo/bin/maturin"
    fi
    say "maturin: $("$MATURIN" --version)"

    WORK="$(mktemp -d)"
    trap 'rm -rf "$WORK"' EXIT
    SRC_URL="$(curl -fsSL "https://pypi.org/pypi/pydantic-core/$PDC_VERSION/json" | python3 -c \
      'import json,sys; d=json.load(sys.stdin); print(next(u["url"] for u in d["urls"] if u["packagetype"]=="sdist"))')"
    say "Mengunduh sdist: $SRC_URL"
    curl -fsSL "$SRC_URL" -o "$WORK/pydantic_core.tar.gz"
    tar xzf "$WORK/pydantic_core.tar.gz" -C "$WORK"
    (
      # Direktori hasil ekstrak sdist ternormalisasi PEP 625 (underscore).
      cd "$WORK"/pydantic[-_]core-"$PDC_VERSION"
      # Profil release pydantic-core memakai fat LTO + codegen-units=1 yang
      # menghabiskan RAM HP. Thin LTO + lebih banyak unit sedikit lebih
      # lambat di hasil akhir, tapi build benar-benar selesai.
      export CARGO_BUILD_JOBS="$JOBS"
      export CARGO_PROFILE_RELEASE_LTO=thin
      export CARGO_PROFILE_RELEASE_CODEGEN_UNITS=16
      export CARGO_PROFILE_RELEASE_STRIP=true
      # maturin tidak bisa mendeteksi level API Android di container (tidak
      # ada getprop); clang Termux arm64 menargetkan API 24 = tag wheel.
      export ANDROID_API_LEVEL="${ANDROID_API_LEVEL:-24}"
      say "Mengompilasi pydantic-core (thin LTO, ~10-25 menit)"
      "$MATURIN" build --release --out "$WORK/dist" -i python3
    )
    uv pip install --system "$WORK"/dist/pydantic_core-*.whl
    if [ -n "${COLAB_MCP_WHEEL_OUT:-}" ]; then
      mkdir -p "$COLAB_MCP_WHEEL_OUT"
      cp "$WORK"/dist/pydantic_core-*.whl "$COLAB_MCP_WHEEL_OUT"/
    fi
    trap - EXIT
    rm -rf "$WORK"
  fi
  if [ -n "$DL" ]; then rm -rf "$DL"; fi
  python3 -c "import pydantic_core; print('pydantic-core', pydantic_core.__version__)"
fi

# --- 3. server MCP (FastMCP 1.x — WAJIB <2) ----------------------------------
say "Memasang mcp-server-colab-exec==$COLAB_EXEC_VERSION dengan mcp[cli]==$MCP_VERSION"
uv pip install --system \
  "mcp-server-colab-exec==$COLAB_EXEC_VERSION" \
  "mcp[cli]==$MCP_VERSION" \
  "pydantic==$PYDANTIC_VERSION"

# Finalisasi manifest uninstall (paket yang muncul setelah install ini).
if [ ! -f "$MANIFEST" ] && [ -s "$INSTALL_DIR/.before.txt" ]; then
  python3 -c "$LIST_PKGS" > "$INSTALL_DIR/.after.txt" 2>/dev/null || true
  comm -13 "$INSTALL_DIR/.before.txt" "$INSTALL_DIR/.after.txt" > "$MANIFEST"
  rm -f "$INSTALL_DIR/.before.txt" "$INSTALL_DIR/.after.txt"
  say "Manifest uninstall ditulis: $(wc -l < "$MANIFEST") paket ditambahkan oleh install ini"
elif [ -f "$MANIFEST" ]; then
  say "Manifest uninstall lama dipertahankan ($(wc -l < "$MANIFEST") entri)"
fi

# --- 4. launcher -------------------------------------------------------------
say "Menyalin launcher ke $INSTALL_DIR"
mkdir -p "$INSTALL_DIR"
for f in colab_mcp_dns.py colab_persistent.py colab_cli_bionic.py check_local.py; do
  cp "$SCRIPT_DIR/scripts/$f" "$INSTALL_DIR/$f"
  chmod +x "$INSTALL_DIR/$f"
done
cp "$SCRIPT_DIR/scripts/colab-auth.sh" "$INSTALL_DIR/colab-auth.sh"
cp "$SCRIPT_DIR/scripts/colab-cli" "$INSTALL_DIR/colab-cli"
chmod +x "$INSTALL_DIR/colab-auth.sh" "$INSTALL_DIR/colab-cli"

printf '\n\033[1;32mInstall selesai.\033[0m\n'
cat <<EOF

Langkah berikutnya
------------------
1) Autentikasi Google sekali saja (halaman consent dibuka di browser HP):

     bash scripts/colab-auth.sh

   Token tersimpan di ~/.config/colab-exec/token.json

2) Uji protokol lokal tanpa GPU/auth (server menjawab initialize + daftar tool):

     python3 scripts/check_local.py

3) Uji GPU sungguhan (mengalokasikan T4 gratis lalu mencetak nama GPU):

     bash scripts/verify.sh

4) Arahkan klien MCP-mu ke launcher persistent (disarankan — 26 tool,
   runtime Colab tetap hangat antar panggilan):

     command: python3
     args:    $INSTALL_DIR/colab_persistent.py

   Contoh konfigurasi OpenCode: examples/opencode.json
   Server upstream polos (3 tool, GPU dilepas tiap panggilan):
     $INSTALL_DIR/colab_mcp_dns.py
   CLI tanpa klien MCP:
     $INSTALL_DIR/colab-cli --help

Dokumentasi: docs/TOOLS.md, docs/ARCHITECTURE.md,
docs/BUILD-FROM-SOURCE.md, docs/TROUBLESHOOTING.md
EOF
