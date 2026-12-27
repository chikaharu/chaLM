#!/usr/bin/env python3
"""webhook receiver: results arrive smoothly.

POST /webhook  -> append one JSON event, broadcast to listeners
GET  /events   -> Server-Sent Events stream (smooth receiving)
GET  /         -> tiny status page
Stdlib only. Usage: python3 webhook.py [port]
"""
import json
import queue
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

LISTENERS = []
EVENTS = []
LOCK = threading.Lock()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        if self.path != "/webhook":
            self.send_response(404)
            self.end_headers()
            return
        length = int(self.headers.get("Content-Length", 0))
        raw = self.rfile.read(length)
        try:
            event = json.loads(raw or b"{}")
        except Exception:
            event = {"raw": raw.decode("utf-8", "ignore")}
        with LOCK:
            EVENTS.append(event)
            for q in LISTENERS:
                q.put(event)
        body = json.dumps({"ok": True, "count": len(EVENTS)}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/events":
            q = queue.Queue()
            with LOCK:
                LISTENERS.append(q)
                backlog = list(EVENTS)
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            try:
                for event in backlog:
                    self.wfile.write(
                        f"data: {json.dumps(event)}\n\n".encode())
                self.wfile.flush()
                while True:
                    event = q.get(timeout=30)
                    self.wfile.write(
                        f"data: {json.dumps(event)}\n\n".encode())
                    self.wfile.flush()
            except Exception:
                pass
            finally:
                with LOCK:
                    if q in LISTENERS:
                        LISTENERS.remove(q)
            return
        body = (f"chaLM webhook receiver: {len(EVENTS)} events, "
                f"POST /webhook, GET /events (SSE)\n").encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def main():
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8787
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print(f"webhook receiver http://127.0.0.1:{port}/webhook "
          f"events http://127.0.0.1:{port}/events")
    server.serve_forever()


if __name__ == "__main__":
    main()
