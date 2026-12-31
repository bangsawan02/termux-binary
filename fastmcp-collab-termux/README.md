# fastmcp-collab-termux

**Google Colab GPU dari Termux (Android) lewat FastMCP/MCP.** Jalankan kode —
termasuk beban GPU T4/L4 — dari klien MCP apa pun (OpenCode, Claude Code,
Cursor, Cline) langsung dari HP, tanpa root dan tanpa desktop browser.

Paket ini memasang server upstream [`mcp-server-colab-exec`](https://pypi.org/project/mcp-server-colab-exec/)
(sebuah MCP server berbasis **FastMCP** dari `mcp` SDK 1.x) plus launcher yang
mengadaptasikannya untuk Android/Termux: perbaikan DNS-over-HTTPS, launcher
kernel persisten (runtime tetap hangat, **26 tool**), dan CLI tanpa klien MCP.

```
Klien MCP ──stdio──▶ launcher Termux ──▶ mcp-server-colab-exec (FastMCP)
                       ├─ patch DNS (IPv4-first + DoH fallback)
                       └─ sesi Colab hangat (opsional, persisten)
                                                │
                                                ▼
                                     Google Colab T4/L4 · kernel Jupyter
```

## Yang Anda dapatkan

| Launcher | Isi | Kapan dipakai |
|---|---|---|
| `scripts/colab_persistent.py` | 26 tool; satu runtime + kernel Colab **tetap hangat** antar panggilan (model dimuat sekali, tetap di VRAM) | **Disarankan** — lihat `docs/TOOLS.md` |
| `scripts/colab_mcp_dns.py` | Server upstream polos (3 tool: execute/file/notebook) + patch DNS; GPU dilepas setelah tiap panggilan | Ringan/uji cepat |
| `scripts/colab-cli` | CLI penuh tanpa klien MCP: `auth login`, `run`, `push`/`pull`, `det start`, `kernels`, … | Pemakaian manual di shell |

## Persyaratan

- Termux (build F-Droid/GitHub) di perangkat **aarch64**, koneksi internet.
- Akun Google dengan akses Colab (tier gratis T4 dapat dipakai; kuota & batas sesi gratis tetap berlaku).
- Ruang kosong ±2 GB saat install (lebih besar bila jalur build-from-source terpakai).
- Python tidak perlu dipasang manual — installer yang memasangnya.

## Mulai cepat (di Termux)

Salin ZIP proyek ini ke HP (adb push, USB, Telegram, dll.), lalu di Termux:

```bash
pkg install -y unzip   # sekali saja bila unzip belum ada
unzip fastmcp-collab-termux.zip
cd fastmcp-collab-termux

bash install-termux.sh        # paket dasar + pydantic-core + server + launcher
bash scripts/colab-auth.sh    # sekali: consent Google, dibuka di browser HP
python3 scripts/check_local.py  # uji protokol lokal (tanpa GPU/auth)
bash scripts/verify.sh        # uji GPU: alokasi T4 gratis + cetak nama GPU
```

Lalu arahkan OpenCode (atau klien MCP lain) ke launcher persisten —
contoh siap pakai di [`examples/opencode.json`](examples/opencode.json):

```json
{
  "mcp": {
    "colab-exec": {
      "type": "local",
      "command": [
        "/data/data/com.termux/files/usr/bin/python3",
        "/data/data/com.termux/files/home/.local/share/fastmcp-collab-termux/colab_persistent.py"
      ],
      "enabled": true
    }
  }
}
```

Bila Anda memasang dengan `FASTMCP_COLLAB_DIR` khusus, sesuaikan path argumennya.

### Apa yang dilakukan `install-termux.sh`?

1. `pkg install python python-pip uv python-rpds-py python-cryptography curl git unzip tar`
   (`uv` dipakai untuk semua install Python — pip bawaan Termux sering rusak untuk wheel.)
2. **pydantic-core** (Rust, tidak ada wheel Android di PyPI) — dicari berurutan:
   **wheel prebuilt yang terbundel di `./dist/` dalam ZIP ini** (`pydantic_core-2.46.5-cp314-cp314-android_24_arm64_v8a.whl`, ±16 detik)
   → wheel prebuilt release CI (checksum SHA-256 diverifikasi) → extra-index Android
   → **build dari source** dengan maturin (15–40 menit di HP; fallback terakhir).
   Wheel terbundel hanya cocok untuk **Python 3.14 + aarch64**; versi Python lain otomatis lanjut ke tahap berikutnya.
3. `uv pip install --system mcp-server-colab-exec==0.1.0 "mcp[cli]==1.30.0" "pydantic==2.13.5"`
4. Launcher disalin ke `~/.local/share/fastmcp-collab-termux/` dan manifest paket dicatat untuk uninstall.

Installer **idempotent** — menjalankan ulang melewati langkah yang sudah selesai.

## Versi ter-pin (dan alasannya)

| Paket | Versi | Alasan |
|---|---|---|
| `mcp[cli]` | **1.30.0** | FastMCP (`mcp.server.fastmcp`) **dihapus di mcp 2.x** — server upstream crash bila di-upgrade |
| `pydantic` | **2.13.5** | Kombinasi yang terverifikasi; mewajibkan core di bawah |
| `pydantic-core` | **2.46.5** | Versi ini wheel Android-nya (`cp314/android_24_arm64_v8a`) tersedia di release CI repo acuan |
| `mcp-server-colab-exec` | **0.1.0** | Server Colab upstream (PyPI) |

Detail: [`requirements-termux.txt`](requirements-termux.txt) · override env tersedia di header `install-termux.sh`
(`MCP_VERSION`, `PYDANTIC_VERSION`, `PDC_VERSION`, `CARGO_BUILD_JOBS=1` untuk HP RAM kecil).

> Python Termux selain 3.14 tidak cocok dengan wheel prebuilt di atas — installer otomatis jatuh ke extra-index/build source. Untuk memproduksi wheel versi Python Anda sendiri, push proyek ini ke GitHub lalu jalankan workflow `.github/workflows/termux-wheels.yml` (*Actions → Run workflow*); wheel ter-build di container Termux resmi pada runner arm64 dan terlampir ke Release.

## Uji

```bash
python3 scripts/check_local.py                 # handshake MCP + daftar tool (±30 dtk, tanpa GPU)
python3 scripts/check_local.py --launcher dns  # varian server polos (3 tool)
python3 tests/test_dns_patch.py                # unit test patch DNS (mock, tanpa jaringan)
python3 tests/test_colab_persistent.py         # mock test launcher persisten (tanpa jaringan/GPU)
bash scripts/verify.sh                         # uji ujung-ke-ujung di GPU Colab asli (butuh auth)
```

## Struktur proyek

```
fastmcp-collab-termux/
├── install-termux.sh          # installer Termux (idempotent)
├── uninstall-termux.sh        # --purge hapus token, --toolchain hapus rust/maturin
├── requirements-termux.txt    # pin versi + alasan (referensi)
├── scripts/
│   ├── colab_mcp_dns.py       # launcher polos: server upstream + patch DNS
│   ├── colab_persistent.py    # launcher utama: kernel hangat, 26 tool
│   ├── colab_cli_bionic.py    # CLI colab-cli (auth/run/push/detached/…)
│   ├── colab-cli              # wrapper shell untuk CLI di atas
│   ├── colab-auth.sh          # OAuth Google (URL consent dibuka di browser HP)
│   ├── check_local.py         # smoke test protokol MCP tanpa GPU/auth
│   └── verify.sh              # check_local + alokasi T4 & cetak GPU
├── tests/                     # mock test DNS + launcher persisten
├── examples/                  # contoh config OpenCode (persistent & plain)
├── dist/                      # wheel Android prebuilt terbundel (cp314) + checksums.txt — diabaikan git, hanya untuk ZIP
├── docs/                      # TOOLS, ARCHITECTURE, BUILD-FROM-SOURCE, TROUBLESHOOTING
├── .github/workflows/         # CI build wheel pydantic-core untuk Termux (arm64)
├── LICENSE                    # MIT (proyek ini)
└── NOTICE                     # atribusi upstream & repo acuan MIT
```

## Status pengujian paket ini

- Smoke test protokol (`check_local.py` untuk kedua launcher: dns = 3 tool,
  persistent = 26 tool) dan seluruh mock test (DNS 8/8, launcher persisten 45/45)
  **lolos di sandbox Linux x86_64** dengan stack ter-pin yang sama
  (Python 3.13, mcp 1.30.0, pydantic 2.13.5/core 2.46.5).
- Alokasi GPU Colab ujung-ke-ujung dan jalur wheel Android hanya bisa dibuktikan
  di perangkat Termux asli dengan akun Google Anda: jalankan `bash scripts/verify.sh`
  setelah `bash scripts/colab-auth.sh`. Workflow CI di `.github/workflows/` melakukan
  verifikasi yang sama secara otomatis di container Termux arm64.

## Troubleshooting

Lihat [`docs/TROUBLESHOOTING.md`](docs/TROUBLESHOOTING.md) — kegagalan nyata yang
pernah ditemui beserta perbaikannya (DNS IPv6-only, `mcp 2.x` tanpa FastMCP,
pip Termux rusak, build Rust kehabisan RAM, token kedaluwarsa, …).

## Uninstall

```bash
bash uninstall-termux.sh              # paket Python + launcher pergi; token disimpan
bash uninstall-termux.sh --purge      # sekalian token/sesi di ~/.config/colab-exec
bash uninstall-termux.sh --toolchain  # sekalian rust/clang/cmake/maturin
```

## Kredit & lisensi

- Server MCP: `mcp-server-colab-exec` oleh Paritosh Dwivedi (pdwi2020) — diunduh dari PyPI, bukan bagian repo ini.
- Launcher persisten, CLI, auth, workflow CI wheel, dan sebagian dokumentasi diadaptasi dari
  [`bd-loser/colab-mcp-termux`](https://github.com/bd-loser/colab-mcp-termux) (MIT) — lihat [`NOTICE`](NOTICE).
- Proyek ini (installer, patch DNS, smoke test, dokumentasi) berlisensi MIT — lihat [`LICENSE`](LICENSE).

> **Disclaimer:** `mcp-server-colab-exec` menggerakkan Google Colab melalui API internal
> tidak resmi memakai klien OAuth ekstensi VS Code Colab. Penggunaan dapat dibatasi/diblokir/diubah
> Google kapan saja dan mungkin tunduk pada Ketentuan Layanan Colab. Menahan runtime berarti
> kuota tier gratis Anda terpakai seperti notebook yang dibiarkan terbuka. Gunakan dengan tanggung jawab sendiri.
