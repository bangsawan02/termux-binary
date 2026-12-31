#!/usr/bin/env python3
"""Bridge SSH <-> WebSocket dengan HANYA Python stdlib (pengganti websocat).

Dipakai sebagai ProxyCommand ssh dari Termux:

  ssh -o "ProxyCommand=python3 ~/ws_bridge.py 'wss://HOST/ssh?access_token=TOKEN'" \
      -o StrictHostKeyChecking=accept-new -p 2223 root@127.0.0.1

Penting: HOST di dalam URL wss:// adalah host PUBLIK gateway
(domain yang kamu buka di browser), BUKAN 127.0.0.1 — bagian sesudah
ProxyCommand tidak dipakai untuk koneksi, hanya `user@127.0.0.1 -p 2223`.

Bila handshake gagal, pesan HTTP-nya ditulis ke stderr (bukan stdout,
jadi protokol SSH tidak tercemar) agar penyebabnya terlihat.
"""
import base64
import hashlib
import os
import socket
import ssl
import sys
import threading
import urllib.parse

GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"


def log(*a):
    print("[ws_bridge]", *a, file=sys.stderr, flush=True)


def read_exact(f, n):
    chunks = []
    got = 0
    while got < n:
        chunk = f.read(n - got)
        if not chunk:
            raise EOFError("koneksi tertutup di tengah frame")
        chunks.append(chunk)
        got += len(chunk)
    return b"".join(chunks)


def xor_mask(payload, mask):
    if not payload:
        return payload
    stream = (mask * (len(payload) // 4 + 1))[: len(payload)]
    x = int.from_bytes(payload, "big") ^ int.from_bytes(stream, "big")
    return x.to_bytes(len(payload), "big")


def send_frame(sock, opcode, payload):
    mask = os.urandom(4)
    n = len(payload)
    if n < 126:
        head = bytes([0x80 | opcode, 0x80 | n])
    elif n < 65536:
        head = bytes([0x80 | opcode, 0x80 | 126]) + n.to_bytes(2, "big")
    else:
        head = bytes([0x80 | opcode, 0x80 | 127]) + n.to_bytes(8, "big")
    sock.sendall(head + mask + xor_mask(payload, mask))


def main():
    if len(sys.argv) < 2:
        log("pakai: ws_bridge.py 'ws(s)://HOST/ssh?access_token=TOKEN'")
        return 2
    url = urllib.parse.urlparse(sys.argv[1])
    if url.scheme not in ("ws", "wss") or not url.hostname:
        log(f"URL tidak valid: {sys.argv[1].split('?')[0]}?...")
        return 2
    host = url.hostname
    port = url.port or (443 if url.scheme == "wss" else 80)
    resource = url.path or "/"
    if url.query:
        resource += "?" + url.query

    raw = socket.create_connection((host, port), timeout=15)
    if url.scheme == "wss":
        ctx = ssl.create_default_context()
        raw = ctx.wrap_socket(raw, server_hostname=host)
    f = raw.makefile("rb")

    key = base64.b64encode(os.urandom(16)).decode()
    host_hdr = host if (port in (80, 443) and ":" not in host) else f"{host}:{port}"
    req = (
        f"GET {resource} HTTP/1.1\r\n"
        f"Host: {host_hdr}\r\n"
        "Upgrade: websocket\r\n"
        "Connection: Upgrade\r\n"
        f"Sec-WebSocket-Key: {key}\r\n"
        "Sec-WebSocket-Version: 13\r\n"
        "\r\n"
    )
    raw.sendall(req.encode())

    status_line = f.readline().decode(errors="replace").strip()
    headers = {}
    while True:
        line = f.readline()
        if not line or line in (b"\r\n", b"\n"):
            break
        text = line.decode(errors="replace").rstrip("\r\n")
        if ":" in text:
            k, v = text.split(":", 1)
            headers[k.strip().lower()] = v.strip()
    if " 101 " not in f" {status_line} ":
        log(f"handshake gagal: {status_line} (headers: {sorted(headers)})")
        return 3
    expect = base64.b64encode(
        hashlib.sha1((key + GUID).encode()).digest()).decode()
    if headers.get("sec-websocket-accept") != expect:
        log("Sec-WebSocket-Accept tidak cocok — bukan server WebSocket yang diharapkan")
        return 3
    log("terhubung:", status_line)

    def pump_stdin():
        try:
            while True:
                chunk = os.read(0, 65536)
                if not chunk:
                    break
                send_frame(raw, 0x2, chunk)
        except Exception:
            pass
        try:
            send_frame(raw, 0x8, b"")
        except Exception:
            pass

    t = threading.Thread(target=pump_stdin, daemon=True)
    t.start()

    frag = []
    try:
        while True:
            b0, b1 = read_exact(f, 2)
            fin = bool(b0 & 0x80)
            opcode = b0 & 0x0F
            masked = bool(b1 & 0x80)
            ln = b1 & 0x7F
            if ln == 126:
                ln = int.from_bytes(read_exact(f, 2), "big")
            elif ln == 127:
                ln = int.from_bytes(read_exact(f, 8), "big")
            mask = read_exact(f, 4) if masked else None
            payload = read_exact(f, ln) if ln else b""
            if mask:
                payload = xor_mask(payload, mask)
            if opcode == 0x8:
                break
            if opcode == 0x9:
                send_frame(raw, 0xA, payload)
                continue
            if opcode == 0xA:
                continue
            if opcode in (0x1, 0x2):
                frag = [payload]
                if fin:
                    os.write(1, b"".join(frag))
                    frag = []
            elif opcode == 0x0:
                frag.append(payload)
                if fin:
                    os.write(1, b"".join(frag))
                    frag = []
    except (EOFError, ConnectionError, OSError) as exc:
        log("koneksi selesai:", exc)
    finally:
        try:
            raw.close()
        except Exception:
            pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
