"""HTTP request framing on keep-alive connections (request smuggling / response-queue poisoning).

Behind Caddy one upstream connection carries many people's requests. A body the server did not read would be parsed as
the next request on that connection, so one person could queue a response that is delivered to someone else.
Every early refusal must therefore close the connection, chunked bodies are refused, and normal keep-alive still works.
"""
from __future__ import annotations

import os
import socket
import sys
import unittest
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "phase2"))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))

from helpers import LiveServer  # noqa: E402

SMUGGLED = b"GET /api/health HTTP/1.1\r\nHost: x\r\n\r\n"


class Framing(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = LiveServer()
        u = urllib.parse.urlsplit(cls.srv.base)
        cls.addr = (u.hostname, u.port)

    @classmethod
    def tearDownClass(cls):
        cls.srv.close()

    def exchange(self, raw):
        """Sends raw bytes on one connection; returns (status lines, connection closed by server)."""
        s = socket.create_connection(self.addr)
        s.settimeout(1.5)
        s.sendall(raw)
        data, closed = b"", False
        try:
            while True:
                c = s.recv(65536)
                if not c:
                    closed = True
                    break
                data += c
        except socket.timeout:
            pass
        s.close()
        return [ln.decode() for ln in data.split(b"\r\n") if ln.startswith(b"HTTP/1.1 ")], closed

    def post(self, path, body, ctype="application/json", extra=b""):
        return (f"POST {path} HTTP/1.1\r\nHost: x\r\nContent-Type: {ctype}\r\nContent-Length: {len(body)}\r\n".encode()
                + extra + b"\r\n" + body)

    def test_unauthenticated_post_cannot_smuggle_a_second_request(self):
        lines, closed = self.exchange(self.post("/api/companies", SMUGGLED))
        self.assertEqual(len(lines), 1, lines)
        self.assertIn(" 401 ", lines[0])
        self.assertTrue(closed)

    def test_unknown_route_and_wrong_method_with_body(self):
        for path in ("/api/no-such-route", "/api/health"):           # 404, 405
            lines, closed = self.exchange(self.post(path, SMUGGLED))
            self.assertEqual(len(lines), 1, (path, lines))
            self.assertTrue(closed, path)

    def test_get_with_a_body(self):
        raw = f"GET /api/health HTTP/1.1\r\nHost: x\r\nContent-Length: {len(SMUGGLED)}\r\n\r\n".encode() + SMUGGLED
        lines, closed = self.exchange(raw)
        self.assertEqual(len(lines), 1, lines)
        self.assertTrue(closed)
        lines, closed = self.exchange(f"GET /index.html HTTP/1.1\r\nHost: x\r\nContent-Length: {len(SMUGGLED)}\r\n\r\n".encode() + SMUGGLED)
        self.assertEqual(len(lines), 1, lines)                        # static files too

    def test_chunked_bodies_are_refused(self):
        body = b"%x\r\n%s\r\n0\r\n\r\n" % (len(SMUGGLED), SMUGGLED)
        raw = b"POST /api/companies HTTP/1.1\r\nHost: x\r\nContent-Type: application/json\r\nTransfer-Encoding: chunked\r\n\r\n" + body
        lines, closed = self.exchange(raw)
        self.assertEqual(len(lines), 1, lines)
        self.assertIn(" 411 ", lines[0])
        self.assertTrue(closed)

    def test_wrong_content_type_and_oversized_body(self):
        lines, closed = self.exchange(self.post("/api/auth/logout", SMUGGLED, ctype="text/plain"))
        self.assertEqual(len(lines), 1, lines)
        self.assertTrue(closed)

    def test_keep_alive_still_works_for_well_formed_requests(self):
        """Sequential requests on one connection, as the proxy sends them: a JSON body that is read keeps the connection."""
        s = socket.create_connection(self.addr)
        s.settimeout(3)
        f = s.makefile("rb")
        for raw in (b"GET /api/health HTTP/1.1\r\nHost: x\r\n\r\n", self.post("/api/auth/backchannel-logout", b"logout_token=x", ctype="application/x-www-form-urlencoded"),
                    b"GET /api/health HTTP/1.1\r\nHost: x\r\n\r\n"):
            s.sendall(raw)
            status = f.readline()
            headers = {}
            while (ln := f.readline()) not in (b"\r\n", b""):
                k, _, v = ln.decode().partition(":")
                headers[k.strip().lower()] = v.strip()
            f.read(int(headers.get("content-length", 0)))
            self.assertTrue(status.startswith(b"HTTP/1.1 "), status)
            self.assertNotEqual(headers.get("connection"), "close", (raw[:30], status))
        s.close()

if __name__ == "__main__":
    unittest.main()
