# termux-binary

Kumpulan **paket binary & installer khusus Termux (Android, aarch64)** yang
sudah jadi — tinggal salin ke HP, jalankan installer-nya, langsung jalan
tanpa build berjam-jam di perangkat.

Setiap paket hidup di foldernya sendiri dengan README dan installer
masing-masing, supaya paket baru bisa ditambahkan berdampingan tanpa
mengganggu yang lama.

## Paket

| Paket | Folder | Deskripsi | Binary terbundel |
|---|---|---|---|
| **fastmcp-collab-termux** | [`fastmcp-collab-termux/`](fastmcp-collab-termux/) | Google Colab GPU (T4/L4) dari Termux lewat FastMCP/MCP — 26 tool, kernel Colab tetap hangat | `dist/pydantic_core-2.46.5-cp314-cp314-android_24_arm64_v8a.whl` (Python 3.14, aarch64) + `checksums.txt` |

### Paket pertama: fastmcp-collab-termux

```bash
# di Termux (setelah clone / salin folder repo ini):
cd termux-binary/fastmcp-collab-termux
bash install-termux.sh          # wheel cp314 terbundel langsung terpakai bila Python 3.14
bash scripts/colab-auth.sh      # sekali: consent Google
python3 scripts/check_local.py  # uji protokol tanpa GPU
bash scripts/verify.sh          # uji GPU Colab asli (T4/L4)
```

Detail lengkap (arsitektur, daftar tool, troubleshooting) ada di
[`fastmcp-collab-termux/README.md`](fastmcp-collab-termux/README.md).

## Konvensi paket baru

Supaya repo ini tetap rapi seiring bertambahnya paket khusus Termux:

1. Satu paket = satu folder root baru (`<nama-paket>/`), berisi README sendiri.
2. Binary jadi ditaruh di `<nama-paket>/dist/` beserta `checksums.txt`
   (SHA-256) — installer paket selalu memeriksa `dist/` lokal lebih dulu
   sebelum mengunduh atau mengompilasi dari source.
3. Setiap binary dicatat di tabel paket di README ini: nama file, arsitektur,
   versi Python/runtime yang cocok, dan sumber/asalnya.
4. Installer bersifat idempotent dan tidak mengasumsikan root.

## Lisensi

Masing-masing paket membawa LICENSE/NOTICE-nya sendiri (lihat folder paket).
