"""A local stand-in for S3 and for the skeleton URLs on raw.githubusercontent.com.

``/s3/<key>`` serves an object of the bucket; a missing key answers 404 with the XML
body S3 sends. ``/raw/<release>/templateflow/conf/<name>`` serves a skeleton file.
Client processes reach it through ``runtime/sitecustomize.py``.
"""

from __future__ import annotations

import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote, urlsplit

from archive import State

NO_SUCH_KEY = (
    b'<?xml version="1.0" encoding="UTF-8"?>\n'
    b'<Error><Code>NoSuchKey</Code><Message>The specified key does not exist.</Message>'
    b'</Error>'
)


class Server:
    def __init__(self):
        self.state = State()
        self.requests: list[str] = []
        server = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802
                self._answer(body=True)

            def do_HEAD(self):  # noqa: N802
                self._answer(body=False)

            def _answer(self, body: bool):
                path = unquote(urlsplit(self.path).path)
                server.requests.append(path)
                data = None
                if path.startswith('/s3/'):
                    data = server.state.s3.get(path[len('/s3/') :])
                elif path.startswith('/raw/'):
                    data = server.state.raw.get(path.rsplit('/', 1)[-1])
                status = 200 if data is not None else 404
                payload = data if data is not None else NO_SUCH_KEY
                self.send_response(status)
                self.send_header('Content-Length', str(len(payload)))
                self.end_headers()
                if body:
                    self.wfile.write(payload)

            def log_message(self, *args):
                pass

        self.httpd = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.url = f'http://127.0.0.1:{self.httpd.server_address[1]}'
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    def __enter__(self) -> Server:
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.httpd.shutdown()
        self.httpd.server_close()

    def serve(self, state: State) -> None:
        self.state = state
        self.requests.clear()
