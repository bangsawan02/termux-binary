#!/usr/bin/env python3
"""Launcher DNS untuk server Colab MCP di Termux/Android.

Masalah di jaringan HP: resolver lokal sering mengembalikan hanya jawaban
IPv6 (AAAA) untuk colab.research.google.com, padahal rute IPv6 tidak ada
-> koneksi gagal dengan Errno 113 ("No route to host"). Kadang nama host
itu juga gagal di-resolve sama sekali.

Perbaikan (hanya lapisan resolusi nama, tidak menyentuh TLS/SNI):
1. socket.getaddrinfo dibungkus: hasil IPv4 selalu didahulukan.
2. Bila resolusi lokal gagal / hanya IPv6, host di-resolve lewat
   DNS-over-HTTPS (Cloudflare/Google, termasuk bentuk IP) dan jawaban
   A (IPv4) dikembalikan sebagai addrinfo palsu yang valid.
3. Hasil di-cache per proses; pencarian dns.google sendiri tidak boleh
   rekursif (sudah di-pre-seed + dijaga thread-local).

Environment:
  COLAB_MCP_DOH_ENDPOINTS  daftar endpoint DoH dipisah koma (override).
"""
import json
import os
import socket
import threading
import urllib.parse
import urllib.request

_ORIG_GETADDRINFO = socket.getaddrinfo
_CACHE = {"dns.google": ["8.8.8.8", "8.8.4.4"]}  # pre-seed anti-rekursi
_IN_DOH = threading.local()

_DEFAULT_DOH = (
    "https://dns.google/resolve",
    "https://8.8.8.8/resolve",
    "https://8.8.4.4/resolve",
    "https://1.1.1.1/dns-query",
)


def _doh_endpoints():
    extra = os.environ.get("COLAB_MCP_DOH_ENDPOINTS", "").strip()
    if extra:
        return tuple(e.strip() for e in extra.split(",") if e.strip())
    return _DEFAULT_DOH


def _doh_ipv4(host):
    """Resolve `host` ke daftar IPv4 via DoH. Mengembalikan [] bila gagal."""
    if host in _CACHE:
        return _CACHE[host]
    ips = []
    busy = getattr(_IN_DOH, "busy", False)
    _IN_DOH.busy = True
    try:
        for endpoint in _doh_endpoints():
            if busy and "dns.google" in endpoint:
                continue  # jangan resolve dns.google lewat dns.google
            try:
                url = (endpoint + "?"
                       + urllib.parse.urlencode({"name": host, "type": "A"}))
                with urllib.request.urlopen(url, timeout=10) as resp:
                    data = json.load(resp)
                ips = [a["data"] for a in data.get("Answer", [])
                       if a.get("type") == 1 and a.get("data")]
                if ips:
                    break
            except Exception:
                continue
    finally:
        _IN_DOH.busy = False
    _CACHE[host] = ips
    return ips


def _patched(host, port, family=0, type=0, proto=0, flags=0):
    socktype = type or socket.SOCK_STREAM
    try:
        results = _ORIG_GETADDRINFO(host, port, family, type, proto, flags)
    except socket.gaierror:
        results = []

    # IPv4 didahulukan bila pemanggil tidak secara eksplisit meminta IPv6.
    if family in (0, socket.AF_UNSPEC, socket.AF_INET):
        ipv4 = [r for r in results if r[0] == socket.AF_INET]
        if ipv4:
            return ipv4
        host_str = host.decode("utf-8", "ignore") if isinstance(host, bytes) else host
        if host_str and host_str not in ("localhost", "127.0.0.1", "::1"):
            ips = _doh_ipv4(host_str)
            if ips:
                return [(socket.AF_INET, socktype, proto or 6, "",
                         (ip, port if isinstance(port, int) else 0))
                        for ip in ips]
    if results:
        return results
    raise socket.gaierror(socket.EAI_NONAME, "Name or service not known")


def install():
    """Pasang patch getaddrinfo. Aman dipanggil lebih dari sekali."""
    socket.getaddrinfo = _patched


if __name__ == "__main__":
    install()
    from mcp_server_colab_exec.server import main

    main()
