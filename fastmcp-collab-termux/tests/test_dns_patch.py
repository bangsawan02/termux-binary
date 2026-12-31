"""Unit test untuk patch DNS (scripts/colab_mcp_dns.py).

Semua resolver/DNS-over-HTTPS di-mock: tidak ada jaringan, tidak butuh
GPU/auth. Jalankan:  python3 tests/test_dns_patch.py
"""
import io
import json
import os
import socket
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "scripts"))
import colab_mcp_dns as dns


def v6_tuple():
    return (socket.AF_INET6, socket.SOCK_STREAM, 6, "", ("::1", 443, 0, 0))


def v4_tuple(ip="93.184.216.34"):
    return (socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, 443))


class FakeResp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


class TestPatchedGetaddrinfo(unittest.TestCase):
    def setUp(self):
        self._orig = dns._ORIG_GETADDRINFO
        self._doh = dns._doh_ipv4
        dns._CACHE.clear()
        dns._CACHE["dns.google"] = ["8.8.8.8", "8.8.4.4"]

    def tearDown(self):
        dns._ORIG_GETADDRINFO = self._orig
        dns._doh_ipv4 = self._doh

    def test_ipv4_preferred_over_ipv6(self):
        dns._ORIG_GETADDRINFO = lambda *a, **k: [v6_tuple(), v4_tuple()]
        out = dns._patched("colab.research.google.com", 443)
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0][0], socket.AF_INET)
        self.assertEqual(out[0][4], ("93.184.216.34", 443))

    def test_doh_fallback_when_only_ipv6(self):
        dns._ORIG_GETADDRINFO = lambda *a, **k: [v6_tuple()]
        dns._doh_ipv4 = lambda host: ["1.2.3.4"]
        out = dns._patched("colab.research.google.com", 443)
        self.assertEqual(out[0][0], socket.AF_INET)
        self.assertEqual(out[0][4][0], "1.2.3.4")

    def test_doh_fallback_when_local_resolution_fails(self):
        def boom(*a, **k):
            raise socket.gaierror(socket.EAI_NONAME, "nope")
        dns._ORIG_GETADDRINFO = boom
        dns._doh_ipv4 = lambda host: ["5.6.7.8"]
        out = dns._patched("colab.research.google.com", 443)
        self.assertEqual(out[0][4][0], "5.6.7.8")

    def test_gaierror_when_nothing_resolves(self):
        def boom(*a, **k):
            raise socket.gaierror(socket.EAI_NONAME, "nope")
        dns._ORIG_GETADDRINFO = boom
        dns._doh_ipv4 = lambda host: []
        with self.assertRaises(socket.gaierror):
            dns._patched("tidak-ada.invalid", 443)

    def test_localhost_never_uses_doh(self):
        def boom(*a, **k):
            raise socket.gaierror(socket.EAI_NONAME, "nope")
        dns._ORIG_GETADDRINFO = boom

        def forbidden(host):
            raise AssertionError("DoH tidak boleh dipanggil untuk localhost")
        dns._doh_ipv4 = forbidden
        with self.assertRaises(socket.gaierror):
            dns._patched("localhost", 8000)

    def test_explicit_ipv6_request_passes_through(self):
        dns._ORIG_GETADDRINFO = lambda *a, **k: [v6_tuple()]
        dns._doh_ipv4 = lambda host: (_ for _ in ()).throw(AssertionError())
        out = dns._patched("example.com", 443, family=socket.AF_INET6)
        self.assertEqual(out[0][0], socket.AF_INET6)


class TestDohIpv4(unittest.TestCase):
    def setUp(self):
        self._urlopen = dns.urllib.request.urlopen
        dns._CACHE.clear()
        dns._CACHE["dns.google"] = ["8.8.8.8", "8.8.4.4"]
        os.environ.pop("COLAB_MCP_DOH_ENDPOINTS", None)

    def tearDown(self):
        dns.urllib.request.urlopen = self._urlopen

    def test_parses_only_type_a_answers(self):
        payload = {"Answer": [{"type": 1, "data": "9.9.9.9"},
                              {"type": 28, "data": "2001:db8::1"},
                              {"type": 5, "data": "alias.example."}]}
        seen = []

        def fake_urlopen(url, timeout=10):
            seen.append(url)
            return FakeResp(json.dumps(payload).encode())

        dns.urllib.request.urlopen = fake_urlopen
        self.assertEqual(dns._doh_ipv4("colab.research.google.com"), ["9.9.9.9"])
        self.assertIn("name=colab.research.google.com", seen[0])
        # hasil ter-cache: panggilan kedua tidak menambah request
        self.assertEqual(dns._doh_ipv4("colab.research.google.com"), ["9.9.9.9"])
        self.assertEqual(len(seen), 1)

    def test_falls_through_endpoints_on_failure(self):
        calls = {"n": 0}

        def flaky(url, timeout=10):
            calls["n"] += 1
            if calls["n"] == 1:
                raise OSError("network down")
            return FakeResp(json.dumps(
                {"Answer": [{"type": 1, "data": "8.8.8.8"}]}).encode())

        dns.urllib.request.urlopen = flaky
        self.assertEqual(dns._doh_ipv4("runtime.example.com"), ["8.8.8.8"])
        self.assertGreaterEqual(calls["n"], 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
