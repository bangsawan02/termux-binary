# termux-binary

Kumpulan **paket binary & installer khusus Termux (Android, aarch64)** yang
sudah jadi — tinggal salin/clone ke HP, jalankan installer-nya, langsung
jalan tanpa build berjam-jam di perangkat.

Setiap paket hidup di foldernya sendiri dengan README dan installer
masing-masing, supaya paket baru bisa ditambahkan berdampingan tanpa
mengganggu yang lama.

## Paket

| Paket | Folder | Deskripsi | Binary |
|---|---|---|---|
| **fastmcp-collab-termux** | [`fastmcp-collab-termux/`](fastmcp-collab-termux/) | Google Colab GPU (T4/L4) dari Termux lewat FastMCP/MCP — 26 tool, kernel Colab tetap hangat | `dist/pydantic_core-2.46.5-cp314-cp314-android_24_arm64_v8a.whl` (Python 3.14, aarch64) + `checksums.txt` |
| **frida-mcp-termux** | [`frida-mcp-termux/`](frida-mcp-termux/) | Frida MCP server native Termux (tanpa proot-distro) — 14 tool: enumerasi, spawn, attach, eval, sesi persisten & RPC | Binding resmi via `pkg frida-python`; `frida-server`/Gadget resmi diunduh installer pada versi yang sama (tidak disimpan di repo) |

### fastmcp-collab-termux

```bash
cd termux-binary/fastmcp-collab-termux
bash install-termux.sh          # wheel cp314 terbundel langsung terpakai bila Python 3.14
bash scripts/colab-auth.sh      # sekali: consent Google
python3 scripts/check_local.py  # uji protokol tanpa GPU
bash scripts/verify.sh          # uji GPU Colab asli (T4/L4)
```

Detail lengkap: [`fastmcp-collab-termux/README.md`](fastmcp-collab-termux/README.md).

### frida-mcp-termux

```bash
cd termux-binary/frida-mcp-termux
bash install-termux.sh          # pkg frida-python + perbaikan patchelf + stack MCP + frida-server resmi
python3 scripts/check_local.py  # handshake MCP + daftar tool (frida_status lunak)
bash ~/.local/share/frida-mcp-termux/run_frida_server.sh   # opsional: server loopback
```

Detail lengkap (mode device, batas non-root, alur Gadget):
[`frida-mcp-termux/README.md`](frida-mcp-termux/README.md) dan
[`frida-mcp-termux/docs/GADGET-ROOT.md`](frida-mcp-termux/docs/GADGET-ROOT.md).

### ssh-access (aksesori)

Jembatan klien Termux untuk rute `/ssh` gateway `manus`
(SSH-over-WebSocket): [`ssh-access/`](ssh-access/)
(`ws_bridge.py` stdlib-only sebagai alternatif `websocat`).

## Konvensi paket baru

Supaya repo ini tetap rapi seiring bertambahnya paket khusus Termux:

1. Satu paket = satu folder root baru (`<nama-paket>/`), berisi README sendiri.
2. Binary jadi ditaruh di `<nama-paket>/dist/` beserta `checksums.txt`
   (SHA-256) — installer paket selalu memeriksa `dist/` lokal lebih dulu
   sebelum mengunduh atau mengompilasi dari source. Binary besar dari
   release resmi upstream (mis. frida-server) diunduh installer dari
   sumber resminya dan diverifikasi checksum — bukan disimpan di repo.
3. Setiap paket dicatat di tabel paket di README ini: nama file, arsitektur,
   versi Python/runtime yang cocok, dan sumber/asalnya.
4. Installer bersifat idempotent dan tidak mengasumsikan root.

## Lisensi

Masing-masing paket membawa LICENSE/NOTICE-nya sendiri (lihat folder paket).
