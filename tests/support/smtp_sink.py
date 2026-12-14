"""Development SMTP sink: accepts every message on 127.0.0.1 and writes it to a directory (no delivery, no auth).

    python3 tests/support/smtp_sink.py --port 2525 --dir /tmp/mail

Use it for local Keycloak (email verification, password reset) and for the app's invitation e-mails.
"""
from __future__ import annotations

import argparse
import os
import socketserver
import time


class Handler(socketserver.StreamRequestHandler):
    def w(self, line):
        self.wfile.write((line + "\r\n").encode())

    def handle(self):
        self.w("220 sink ESMTP")
        data, in_data = [], False
        while True:
            raw = self.rfile.readline()
            if not raw:
                return
            line = raw.decode("utf-8", "replace").rstrip("\r\n")
            if in_data:
                if line == ".":
                    in_data = False
                    name = os.path.join(self.server.outdir, f"{time.time():.6f}.eml")
                    with open(name, "w", encoding="utf-8") as f:
                        f.write("\n".join(data))
                    data = []
                    self.w("250 OK")
                else:
                    data.append(line[1:] if line.startswith("..") else line)
                continue
            cmd = line[:4].upper()
            if cmd in ("EHLO", "HELO"):
                self.w("250 sink")
            elif cmd == "DATA":
                in_data = True
                self.w("354 end with .")
            elif cmd == "QUIT":
                self.w("221 bye")
                return
            else:
                self.w("250 OK")


class Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("--port", type=int, default=2525)
    a.add_argument("--dir", default="mail")
    o = a.parse_args()
    os.makedirs(o.dir, exist_ok=True)
    s = Server(("127.0.0.1", o.port), Handler)
    s.outdir = o.dir
    print(f"SMTP sink on 127.0.0.1:{o.port}, writing to {o.dir}", flush=True)
    s.serve_forever()
