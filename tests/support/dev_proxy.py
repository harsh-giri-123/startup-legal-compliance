"""A tiny reverse proxy for browser tests and local development: one origin in front of the app and the development
identity provider, the way Caddy fronts the app and Keycloak in production. /realms/* goes to the identity provider,
everything else to the app. Redirects, cookies and the Host header pass through unchanged. Standard library only."""
from __future__ import annotations

import argparse
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HOP = {"connection", "keep-alive", "proxy-authenticate", "proxy-authorization", "te", "trailers", "transfer-encoding", "upgrade"}


def serve(port, app_port, idp_port):
    class H(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *a):
            pass

        def _go(self):
            target = idp_port if self.path.startswith("/realms/") else app_port
            n = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(n) if n else None
            headers = {k: v for k, v in self.headers.items() if k.lower() not in HOP}
            headers["X-Forwarded-For"] = self.client_address[0]
            c = http.client.HTTPConnection("127.0.0.1", target, timeout=120)
            try:
                c.request(self.command, self.path, body, headers)
                r = c.getresponse()
                data = r.read()
            except OSError:
                self.send_error(502)
                return
            finally:
                c.close()
            self.send_response(r.status, r.reason)
            for k, v in r.getheaders():
                if k.lower() not in HOP and k.lower() != "content-length":
                    self.send_header(k, v)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(data)

        do_GET = do_POST = do_PUT = do_DELETE = do_HEAD = _go

    srv = ThreadingHTTPServer(("127.0.0.1", port), H)
    srv.daemon_threads = True
    srv.serve_forever()


if __name__ == "__main__":
    a = argparse.ArgumentParser(prog="python3 -m tests.support.dev_proxy")
    a.add_argument("--port", type=int, required=True)
    a.add_argument("--app-port", type=int, required=True)
    a.add_argument("--idp-port", type=int, required=True)
    x = a.parse_args()
    serve(x.port, x.app_port, x.idp_port)
