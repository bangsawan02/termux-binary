# ssh-access — koneksi SSH dari Termux ke gateway

Aksesori untuk rute **`/ssh`** di gateway `bangsawan02/manus`
(SSH-over-WebSocket ke dropbear loopback container). Folder ini hanya
berisi jembatan klien untuk Termux — bukan paket yang diinstal ke server.

## Cara 1 — websocat (pendek)

```bash
pkg install -y websocat openssh
ssh -o "ProxyCommand=websocat -b - 'wss://HOST/ssh?access_token=TOKEN'" \
    -o StrictHostKeyChecking=accept-new -p 2223 root@127.0.0.1
```

## Cara 2 — bridge Python stdlib (disarankan bila websocat gagal)

Tidak butuh paket tambahan selain Python Termux itu sendiri:

```bash
curl -o ~/ws_bridge.py https://raw.githubusercontent.com/bangsawan02/termux-binary/main/ssh-access/ws_bridge.py

ssh -o "ProxyCommand=python3 ~/ws_bridge.py 'wss://HOST/ssh?access_token=TOKEN'" \
    -o StrictHostKeyChecking=accept-new -p 2223 root@127.0.0.1
```

## Hal yang paling sering salah

- `HOST` di dalam `wss://…` **harus host publik gateway** (domain yang
  kamu buka di browser), **bukan** `127.0.0.1`. Bagian `root@127.0.0.1 -p 2223`
  hanya alamat semu untuk ssh — koneksi sebenarnya dibentuk ProxyCommand
  ke `HOST` tersebut.
- Skema harus `wss://` (TLS), bukan `https://` dan bukan `ws://` ke host publik.
- `TOKEN` adalah `OPENCODE_PASSWORD` gateway. Password SSH root sama dengan itu.
- Jangan simpan perintah berisi token di tempat yang dibagikan; token di URL
  terlihat di daftar proses Termux sendiri (risikonya sebatas perangkatmu).

## Bila masih gagal — diagnosis cepat

Jalankan satu per satu (ganti TOKEN/HOST, lalu **redaksi token** sebelum
memposting error ke mana pun):

```bash
# 1) TLS + routing publik sampai ke gateway?
curl -I https://HOST/healthz

# 2) handshake WebSocket mentah (harus diam/terhubung, Ctrl-C untuk berhenti):
python3 ~/ws_bridge.py 'wss://HOST/ssh?access_token=TOKEN'
#    Sukses: stderr menampilkan "[ws_bridge] terhubung: HTTP/1.1 101 ..."
#    Gagal : stderr menampilkan status HTTP-nya (401 = token salah,
#            503 = dropbear belum jalan, dsb.)

# 3) websocat saja (tanpa ssh), harusnya menunggu input, bukan langsung error:
websocat -b - 'wss://HOST/ssh?access_token=TOKEN'
```

`[ws_bridge]` sengaja menulis diagnostik ke **stderr** — stdout tetap
saluran protokol SSH murni, jadi pesan-pesan itu aman dilihat dan boleh
dibagikan (setelah token diredaksi) untuk troubleshooting.
