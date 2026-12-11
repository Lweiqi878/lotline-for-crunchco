"""Serve the installed contest desk on local loopback without exposing IRIS."""

import argparse
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from subprocess import SubprocessError
from urllib.parse import urlsplit

from load_demo import docker, inspect, temporary_user


PATHS = {"/holiday-rush/desk", "/holiday-rush/desk.css", "/holiday-rush/desk.js", "/holiday-rush/catalog",
         "/holiday-rush/health", "/holiday-rush/weather", "/holiday-rush/suppliers/performance",
         "/holiday-rush/suppliers/outstanding", "/holiday-rush/suppliers/lead-times"}
LOT = re.compile(r"/holiday-rush/inventory/next-lot/[A-Za-z0-9_-]{1,128}\Z")
FORWARDED = {"content-type", "content-security-policy", "x-content-type-options", "cache-control"}


def response_from_iris(container, path, auth):
    reply = docker("exec", "-i", container, "curl", "--disable", "--silent", "--show-error", "--include",
                   "--max-time", "10", "--config", "-", "http://127.0.0.1:52773" + path,
                   input_text=f'user = "{auth}"\n')
    head, separator, body = reply.partition("\n\n")
    if not separator:
        raise ValueError("IRIS did not send a complete HTTP response.")
    status_line, *fields = head.splitlines()
    code = int(status_line.split()[1])
    headers = [line.split(":", 1) for line in fields if ":" in line]
    return code, [(key, value.strip()) for key, value in headers if key.lower() in FORWARDED], body.encode("utf-8")


def create_server(container, auth, port=0):
    class DeskHandler(BaseHTTPRequestHandler):
        def do_GET(self):
            host = "127.0.0.1:" + str(self.server.server_port)
            if self.headers.get("Host") != host:
                self.send_error(400)
                return
            address = urlsplit(self.path)
            if address.scheme or address.netloc or len(self.path) > 4096:
                self.send_error(400)
                return
            if address.path == "/":
                self.send_response(302)
                self.send_header("Location", "/holiday-rush/desk")
                self.end_headers()
                return
            if address.path == "/favicon.ico":
                self.send_response(204)
                self.end_headers()
                return
            if address.path not in PATHS and LOT.fullmatch(address.path) is None:
                self.send_error(404)
                return
            try:
                status, headers, body = response_from_iris(container, self.path, auth)
            except (OSError, ValueError, RuntimeError, SubprocessError):
                self.send_error(502, "The local SCO desk could not be reached.")
                return
            self.send_response(status)
            for name, value in headers:
                self.send_header(name, value)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_args):
            pass

    return ThreadingHTTPServer(("127.0.0.1", port), DeskHandler)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("container")
    parser.add_argument("--port", type=int, default=0)
    args = parser.parse_args()
    inspect(args.container)
    with temporary_user(args.container, "HolidayRushDeskReader") as auth:
        with create_server(args.container, auth, args.port) as server:
            print(f"Open http://127.0.0.1:{server.server_port}/holiday-rush/desk · Ctrl+C to stop", flush=True)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass
