"""ListenPage: a small web page that plays the microphone while `telemetry microphone` runs.

    with ListenPage("127.0.0.1", LISTEN_PORT) as page:
        page.send(packet)         # to every browser that pressed Listen

    GET /         the page: one Listen button (listen_page.html)
    GET /audio    the raw samples as they arrive (robot/sensors.py MIC_*), until either side stops

On 127.0.0.1 only this computer can open it: there is no login, and it carries people's voices.
Nothing is saved.
"""

import queue
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from h2_bridge.robot.sensors import MIC_SAMPLE_RATE

LISTENER_QUEUE = 20  # ~3 s of packets: a browser further behind misses sound instead of lagging
SEND_TIMEOUT_S = 10.0  # a browser that takes nothing this long is dropped

PAGE = Path(__file__).with_suffix(".html").read_text(encoding="utf-8").replace("SAMPLE_RATE", str(MIC_SAMPLE_RATE))


class ListenPage:
    """Serves the page from its own threads. Raises OSError if the address is taken."""

    def __init__(self, host, port):
        self._listeners = []
        self._lock = threading.Lock()
        self._server = ThreadingHTTPServer((host, port), self._make_handler())
        self._server.daemon_threads = True
        self.url = f"http://{host}:{self._server.server_port}/"

    @property
    def listening(self):
        """How many browsers are listening now."""
        with self._lock:
            return len(self._listeners)

    def send(self, packet):
        """Hand one packet to every listener. Never waits: a full queue misses this packet."""
        with self._lock:
            for listener in self._listeners:
                try:
                    listener.put_nowait(packet)
                except queue.Full:
                    pass

    def __enter__(self):
        threading.Thread(target=self._server.serve_forever, name="listen-page", daemon=True).start()
        return self

    def __exit__(self, *exc_info):
        self._server.shutdown()
        self._server.server_close()

    def _add_listener(self):
        listener = queue.Queue(maxsize=LISTENER_QUEUE)
        with self._lock:
            self._listeners.append(listener)
        return listener

    def _remove_listener(self, listener):
        with self._lock:
            self._listeners.remove(listener)

    def _make_handler(self):
        page = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, fmt, *args):  # the command draws the terminal
                pass

            def do_GET(self):
                if self.path == "/":
                    body = PAGE.encode()
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                elif self.path == "/audio":
                    self._stream()
                else:
                    self.send_error(404)

            def _stream(self):
                self.connection.settimeout(SEND_TIMEOUT_S)
                listener = page._add_listener()
                try:
                    self.send_response(200)
                    self.send_header("Content-Type", "application/octet-stream")
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers()
                    while True:
                        self.wfile.write(listener.get())
                except OSError:  # the browser left, or took nothing for SEND_TIMEOUT_S
                    pass
                finally:
                    page._remove_listener(listener)

        return Handler
