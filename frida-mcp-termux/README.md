# frida-mcp-termux

**Frida sebagai MCP server, native di Termux — tanpa proot-distro.**
Enumerasi proses/aplikasi, spawn, attach, eval JavaScript, load hook file,
dan RPC `rpc.exports` semuanya tersedia sebagai tool MCP (FastMCP) untuk
OpenCode/Claude Code/klien MCP lain di HP yang sama.

Paket ini bagian dari repo [`termux-binary`](../README.md) — kumpulan paket
binary khusus Termux.

```
Klien MCP ──stdio──▶ frida_mcp.py (FastMCP, Python Termux native)
                       └─▶ binding frida-python (pkg resmi Termux)
                             └─▶ device local/remote/usb
                                   └─▶ proses target (agent Frida)
```

## Kenapa bisa native tanpa proot?

Jalur klasik `pip install frida` di Termux selalu mentok: PyPI tidak punya
wheel Android untuk paket `frida`. Paket ini memakai jalur resminya Termux:

- **`pkg install frida-python`** — binding Python dibangun oleh sistem build
  Termux dari frida-core untuk Android (aarch64), ditambah CLI `frida-*`.
- Satu bug hulu yang masih terbuka (`.so` tanpa `DT_NEEDED libpython`
  → `dlopen failed: _Py_NoneStruct`, termux-packages#29101) diperbaiki
  installer secara otomatis dengan `patchelf --add-needed libpython3.14.so`
  (dengan backup `.bak` untuk rollback).
- Server & Gadget diunduh dari **release resmi frida/frida** pada versi yang
  sama persis dengan binding terpasang, SHA-256 diverifikasi dari metadata
  release bila tersedia.

## Tool MCP (14)

| Tool | Fungsi |
|---|---|
| `frida_status` | Versi Frida (klien), device terpilih, daftar device |
| `frida_list_devices` | Semua device yang dikenal Frida |
| `frida_list_processes` | Enumerasi proses (scope `full`/`minimal` bila didukung) |
| `frida_list_applications` | Enumerasi aplikasi terpasang |
| `frida_find_process` | Cari proses dari nama atau pid |
| `frida_spawn` | Spawn program/aplikasi (opsional langsung resume) |
| `frida_resume` / `frida_kill` | Lanjutkan proses suspended / matikan proses |
| `frida_eval` | Attach + jalankan JS satu-tembakan + detach; pesan `send()` dikembalikan |
| `frida_open_session` | Attach dan pertahankan sesi (`session_id`) |
| `frida_session_eval` | Snipet JS dalam sesi (script di-unload sesudahnya) |
| `frida_session_load_file` | Load hook `.js` yang tetap termuat sampai sesi ditutup |
| `frida_session_rpc` | Panggil `rpc.exports.<method>(*args)` dari hook termuat |
| `frida_close_session` | Unload semua hook + detach |

Parameter device di semua tool device: `local` (default) | `usb` | `remote`
(+`address`, default `127.0.0.1:27042`) | `device_id`.

## Mulai cepat (di Termux)

```bash
# dari root repo termux-binary, atau dari folder paket ini bila disalin sendiri:
cd frida-mcp-termux
bash install-termux.sh                  # pkg frida-python + patchelf + MCP stack + frida-server
python3 scripts/check_local.py          # handshake MCP + tools/list (+cek status lunak)
bash ~/.local/share/frida-mcp-termux/run_frida_server.sh   # opsional, terminal lain (loopback)
```

Lalu arahkan OpenCode ke server ini — contoh di [`examples/opencode.json`](examples/opencode.json),
dan coba hook contoh [`examples/hello.js`](examples/hello.js) lewat
`frida_session_load_file`.

Alur khas sebuah investigasi:

```
frida_status → frida_list_processes → frida_find_process(pid|nama)
→ frida_open_session(target) → frida_session_load_file(hook.js)
→ frida_session_eval / frida_session_rpc → frida_close_session
```

## Batasan non-root (baca sebelum berasumsi)

Tanpa root, Android hanya mengizinkan attach ke **proses se-uid** (termasuk
proses Termux sendiri), **aplikasi debuggable pada konteks yang tepat**, dan
**APK yang ditanam Frida Gadget**. Aplikasi sistem/orang lain tidak bisa
di-hook dari Termux non-root semata-mata dengan mengganti nama device —
itu batas ptrace/SELinux Android, bukan batas server ini. Penjelasan
lengkap dan alur Gadget ada di [`docs/GADGET-ROOT.md`](docs/GADGET-ROOT.md).

Catatan lain: di Android 16 terdapat bug hulu Frida terpisah
(frida/frida#3545) yang membuat proses target bisa crash tepat saat hook
pertama dimuat, meski import sudah berhasil. Installer mendeteksi masalah
import (`_Py_NoneStruct`) dan memperbaikinya, tetapi crash invokasi
Android 16 berada di luar kendali paket ini.

## Versi ter-pin

| Komponen | Sumber | Alasan |
|---|---|---|
| `frida` (Python) | `pkg frida-python` (Termux) | Satu-satunya jalur native resmi; PyPI tidak punya wheel Android |
| `frida-server` / Gadget | release resmi `frida/frida`, versi = frida-python terpasang | Klien & server wajib lockstep versi |
| `mcp[cli]` | **1.30.0** (PyPI via uv) | FastMCP ada di `mcp.server.fastmcp` (1.x); mcp 2.x menghapusnya |
| `pydantic` / `pydantic-core` | **2.13.5 / 2.46.5** | Kombinasi terverifikasi; wheel Android cp314 dipakai ulang dari paket saudara `fastmcp-collab-termux/dist/` di repo ini |
| `python-rpds-py`, `python-cryptography` | `pkg` Termux | Dependensi native stack MCP, sudah prebuilt di repo Termux |

Binary hasil unduhan (`frida-server`, Gadget) sengaja **tidak** disimpan di
repo — installer mengunduhnya dari release resmi pada versi yang cocok dan
memverifikasi SHA-256, lalu menaruhnya di `~/.local/share/frida-mcp-termux/`.

## Uji

```bash
python3 tests/test_frida_mcp.py    # mock test logika server (10 test, tanpa device)
python3 scripts/check_local.py     # smoke test protokol + frida_status (lunak)
python3 scripts/check_local.py --strict   # frida_status wajib sukses (butuh device/backend jalan)
```

Paket ini dikembangkan dan diuji di sandbox Linux x86_64: mock test dan
smoke test protokol (termasuk enumerasi device/proses lokal sungguhan)
lolos di sana; attach/injeksi agent ke proses lain bergantung pada izin
ptrace perangkat — di sandbox gVisor injeksi sengaja dibatasi lingkungan,
jadi bukti attach-on-device dilakukan di Termux Anda lewat urutan
`check_local → run_frida_server → frida_eval` pada proses Termux sendiri.

## Struktur

```
frida-mcp-termux/
├── install-termux.sh       # pkg frida-python + patchelf fix + MCP stack + server resmi
├── uninstall-termux.sh     # --with-frida ikut melepas pkg frida-python
├── requirements-termux.txt # pin stack MCP (frida datang dari pkg, bukan pip)
├── scripts/
│   ├── frida_mcp.py        # server FastMCP (14 tool)
│   ├── check_local.py      # smoke test protokol MCP
│   └── run_frida_server.sh # jalankan frida-server loopback yang terunduh
├── tests/test_frida_mcp.py # mock test (device/sesi/RPC/penjaga path)
├── examples/               # config OpenCode + contoh hook hello.js
├── docs/GADGET-ROOT.md     # mode device, batas non-root, bug patchelf, gadget
├── LICENSE                 # MIT (proyek ini)
└── NOTICE                  # atribusi Frida/Termux & pin versi
```

## Uninstall

```bash
bash uninstall-termux.sh              # stack MCP + launcher pergi; pkg frida-python tetap
bash uninstall-termux.sh --with-frida # sekalian pkg frida-python dilepas
```

## Kredit & lisensi

Frida adalah proyek Frida (lisensi wxWindows Library Licence, lihat NOTICE).
Binding Python dan server Android-nya di sini adalah paket resmi Termux dan
binary release resmi Frida — paket ini hanya membungkus keduanya sebagai
server MCP. Kode MCP/installer proyek ini berlisensi MIT ([`LICENSE`](LICENSE)).
