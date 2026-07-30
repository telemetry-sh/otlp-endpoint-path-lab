"""Dependency-free HTTP server for the interactive lab."""

from __future__ import annotations

import json
import mimetypes
import os
import subprocess
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from service.lab import build_telemetry, run_model


ROOT = Path(__file__).resolve().parents[1]
PUBLIC = ROOT / "public"


class LabHandler(BaseHTTPRequestHandler):
    server_version = "OtlpEndpointPathLab/1.0"

    def _json(self, payload, status=HTTPStatus.OK):
        body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def _query(self, parsed):
        values = parse_qs(parsed.query, keep_blank_values=False)
        return {key: value[-1] for key, value in values.items()}

    def _static(self, path):
        requested = "index.html" if path == "/" else path.lstrip("/")
        candidate = (PUBLIC / requested).resolve()
        if PUBLIC.resolve() not in candidate.parents or not candidate.is_file():
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        body = candidate.read_bytes()
        content_type = mimetypes.guess_type(candidate.name)[0] or "application/octet-stream"
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", f"{content_type}; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-cache")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; connect-src 'self'")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        parsed = urlparse(self.path)
        try:
            if parsed.path == "/healthz":
                self._json({"status": "ok", "model": "pkl"})
            elif parsed.path == "/api/simulate":
                self._json(run_model(self._query(parsed)))
            elif parsed.path == "/api/telemetry":
                self._json(build_telemetry(run_model(self._query(parsed))))
            else:
                self._static(parsed.path)
        except (RuntimeError, ValueError, subprocess.SubprocessError) as error:
            self._json(
                {"error": "model execution failed", "detail": str(error)},
                HTTPStatus.INTERNAL_SERVER_ERROR,
            )

    def log_message(self, format_string, *args):
        print(f"{self.address_string()} - {format_string % args}")


def main():
    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", "3000"))
    server = ThreadingHTTPServer((host, port), LabHandler)
    print(f"OTLP Endpoint Path Lab listening on http://{host}:{port}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
