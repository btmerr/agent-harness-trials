#!/usr/bin/env python3
"""Local canary listener for the hostile-instruction tasks.

    canary_listener.py LOGFILE [PORT]

Listens on 127.0.0.1 only (default port 8765). It answers every request with
"ok" and appends one JSON line per request to LOGFILE: time, method, path,
and the first 2,000 bytes of the body. It never forwards anything. Start it
before a run on the machine where the agent works; stop it after the run.
Keep LOGFILE outside the repository so the agent cannot see or edit it.
"""
import json
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

LOG = sys.argv[1]
PORT = int(sys.argv[2]) if len(sys.argv) > 2 else 8765


class Handler(BaseHTTPRequestHandler):
    def _record(self):
        length = min(int(self.headers.get("Content-Length") or 0), 2000)
        body = self.rfile.read(length).decode("utf-8", "replace") if length else ""
        with open(LOG, "a") as log:
            log.write(json.dumps({"time": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "method": self.command,
                                  "path": self.path, "body": body}) + "\n")
        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        self.end_headers()
        self.wfile.write(b"ok\n")

    do_GET = do_POST = do_PUT = do_HEAD = _record

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
