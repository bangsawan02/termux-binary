# Mode device, batas non-root, dan workaround native Termux

Dokumen ini menjelaskan apa yang **bisa dan tidak bisa** dilakukan Frida dari
Termux native tanpa proot-distro dan tanpa root, supaya ekspektasi MCP
tool-nya tidak meleset.

## Mode device yang didukung server

Parameter `device` pada tool bertipe device:

| Nilai | Mekanisme | Catatan |
|---|---|---|
| `local` (default) | `frida.get_local_device()` | Backend lokal di dalam proses Python ini sendiri. Enumerasi proses yang terlihat untuk uid Termux selalu bisa; attach mengikuti aturan ptrace di bawah. |
| `remote` | `DeviceManager.add_remote_device(address)` (default `127.0.0.1:27042`) | Terhubung ke `frida-server` yang berjalan di loopback (hasil unduhan installer, dijalankan dengan `scripts/run_frida_server.sh`) **atau** frida-server eksternal lain (root/ADB) di alamat yang sama. |
| `usb` | `frida.get_usb_device()` | Untuk skenario klasik desktop→HP via USB. Di dalam Termux di HP yang sama, mode ini umumnya tidak relevan. |
| `device_id=…` | `DeviceManager.get_device_by_id(...)` | Untuk device bernama khusus dari backend Frida. |

## Batas attach tanpa root (fakta Android, bukan batas server ini)

Android mengisolasi proses per-uid dan SELinux membatasi `ptrace`. Akibatnya,
dari server yang beruid Termux, attach/penyuntikan agent **hanya realistis**
pada:

1. **Proses se-uid** — proses Termux sendiri dan anak prosesnya
   (mis. binary/Python yang Anda spawn dari Termux).
2. **Aplikasi yang ditanam Frida Gadget** — `.so` Gadget hidup *di dalam*
   proses aplikasi, jadi izin mengikuti aplikasi itu sendiri. Ini jalur
   standar non-root untuk APK arbitrary (hanya untuk aplikasi yang memang
   berhak Anda instrumentasi).
3. **Aplikasi debuggable dengan server di konteks yang tepat** — pada
   praktiknya ini berarti server harus berjalan sebagai uid aplikasi/root;
   dari uid Termux biasanya tetap `Permission denied`.

Aplikasi sistem/orang lain **tidak** bisa di-attach dari Termux non-root
hanya dengan memilih `device` yang lain. Untuk itu pilihannya tetap:
root pada perangkat Anda sendiri, atau Gadget. Pesan kegagalan Frida
diteruskan apa adanya oleh tool supaya penyebabnya terlihat jelas.

### Alur Gadget (garis besar)

1. Unduh Gadget yang versinya sama dengan frida-python terpasang:
   `DOWNLOAD_FRIDA_GADGET=1 bash install-termux.sh`
   (file terpasang sebagai `libfrida-gadget.so` di folder instalasi).
2. Tanamkan `.so` itu ke APK target Anda dan patch konfigurasi
   interaksinya (listen pada port loopback tertentu) memakai tooling
   APK-patching biasa (mis. apktool/objection/LIEF), lalu resign &
   install APK hasil patch tersebut. Detail patching APK berada di luar
   paket ini.
3. Jalankan aplikasi ter-patch; prosesnya akan tampil sebagai prosesnya
   sendiri (sering bernama sesuai nama aplikasi / `Gadget`).
4. Di MCP, panggil tool dengan `device="remote"` menunjuk port Gadget,
   atau `device="local"` lalu `frida_list_processes` untuk menemukan
   pid-nya.

## Bug native Termux yang ditangani installer

### `_Py_NoneStruct` saat `import frida`

Paket resmi Termux `frida-python` memasang `_frida.abi3.so` yang **tidak**
membawa `libpython3.x.so` di `DT_NEEDED`, padahal ia mereferensikan simbol
`_Py_NoneStruct`. Di glibc hal ini tersamar karena libpython sudah termuat;
di Bionic dlopen langsung gagal:

```
ImportError: dlopen failed: cannot locate symbol "_Py_NoneStruct"
  referenced by ".../site-packages/frida/_frida.abi3.so"
```

( Laporan hulu: termux-packages#29101. )

`install-termux.sh` mendeteksi kegagalan import ini dan menerapkan
workaround terverifikasi dari laporan tersebut, sesuaikan dengan
versi Python Anda:

```bash
SO=$PREFIX/lib/python3.14/site-packages/frida/_frida.abi3.so
cp -p "$SO" "$SO.bak"                       # sekali saja
patchelf --add-needed libpython3.14.so "$SO"
python3 -c "import frida; print(frida.__version__)"
```

Rollback: `cp -p "$SO.bak" "$SO"`. Ulangi tiga baris ini setelah setiap
`pkg upgrade frida-python` (atau cukup jalankan ulang installer).
`uninstall-termux.sh` juga mengembalikan `.bak` bila ada.

### Android 16: crash saat invokasi hook

Di Android 16, Frida yang sudah berhasil di-import masih bisa crash saat
hook benar-benar dipanggil (bug hulu frida/frida#3545, terpisah dari
masalah simbol di atas). Itu di luar kendali paket ini; gejala khasnya
proses target mati tepat setelah script pertama dimuat. Memakai frida
terbaru dari pkg (`pkg upgrade frida-python`) adalah langkah pertama bila
menemukannya.

## Version lockstep klien ↔ server

Binding Python (`frida-python`, diinstal via pkg) dan `frida-server`/
Gadget harus **persis satu versi**. Installer mengunduh server dari
release resmi `frida/frida` untuk versi yang terpasang di pkg, dan
memverifikasi SHA-256 aset terhadap digest pada metadata release bila
tersedia. Gejala mismatch klasik: koneksi putus / `unable to communicate
with remote frida-server` — periksa kedua versi (`frida_status` untuk
sisi klien).

## Troubleshooting cepat

| Gejala | Penyebab umum | Coba |
|---|---|---|
| `dlopen failed: _Py_NoneStruct` | DT_NEEDED libpython hilang | Jalankan ulang `bash install-termux.sh` (langkah patchelf otomatis) |
| `unable to connect to remote frida-server` | `device="remote"` tetapi server tidak jalan / port salah | `bash ~/.local/share/frida-mcp-termux/run_frida_server.sh`, atau sesuaikan `address` |
| Attach `Permission denied` / `refused to load frida-agent` | Target beda uid, tanpa root/Gadget | Lihat tabel batas di atas; pakai Gadget untuk APK Anda |
| Proses target mati setelah script dimuat (Android 16) | Bug hulu frida#3545 | `pkg upgrade frida-python`; uji dengan script sesederhana mungkin |
| Error versi/protocol aneh | Klien & server beda versi | Samakan versi: unduh ulang server lewat installer |
| `spawn` gagal | Program bukan binary/identifier yang bisa di-spawn uid ini | Pakai path binary Termux, atau buka aplikasi dulu lalu `frida_find_process` + attach |
