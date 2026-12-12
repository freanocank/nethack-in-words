"""Single-profile, local-only client. Closing a tab never sends a game input."""

import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import threading
import traceback
import urllib.request

from adventure import Adventure, PROFILE

WEB = Path(__file__).resolve().parent / "web"
HOST = "127.0.0.1"
DEFAULT_PORT = 18767
STATIC = {
    "/": ("index.html", "text/html"),
    "/game.js": ("game.js", "application/javascript"),
    "/game.css": ("game.css", "text/css"),
}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, payload, code=200, mime="application/json"):
        if isinstance(payload, dict):
            payload = json.dumps(payload, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; frame-ancestors 'none'; style-src 'self' 'unsafe-inline'; base-uri 'none'; object-src 'none'",
        )
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(payload)

    def local(self):
        return self.headers.get("Host") == self.server.address and self.headers.get(
            "Sec-Fetch-Site", "none"
        ) in ("same-origin", "none")

    def do_GET(self):
        if not self.local():
            return self.reply({}, 403)
        if self.path in STATIC:
            filename, mime = STATIC[self.path]
            return self.reply((WEB / filename).read_bytes(), mime=mime)
        if self.path == "/health":
            return self.reply({"application": "nh-cn-v1"})
        if self.path == "/state":
            with self.server.lock:
                return self.reply({**self.server.game.state(), "token": self.server.token})
        if self.path == "/favicon.ico":
            return self.reply(b"", 204)
        self.reply({}, 404)

    def do_POST(self):
        s = self.server
        if (
            not self.local()
            or self.path != "/act"
            or self.headers.get("Origin") != "http://" + s.address
            or self.headers.get("X-Game-Token") != s.token
            or self.headers.get("Content-Type") != "application/json"
        ):
            return self.reply({}, 403)
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 4096:
                raise ValueError()
            data = json.loads(self.rfile.read(length))
            text = data["text"]
            kind = data.get("kind", "say")
            if not isinstance(text, str) or len(text) > 160 or kind not in ("say", "key", "resume", "sync"):
                raise ValueError()
        except (ValueError, KeyError, TypeError):
            return self.reply({}, 400)
        with s.lock:
            if data.get("revision") != s.game.revision:
                return self.reply(s.game.state(), 409)
            try:
                state = s.game.act(text, kind)
            except Exception:
                traceback.print_exc()
                s.game.revision = secrets.token_hex(8)
                return self.reply({"error": "游戏没有正常返回。请刷新后核对当前画面。"}, 500)
            return self.reply(state)


def show(url):
    if sys.platform == "darwin":
        cmd = ["open"]
        if Path("/Applications/Google Chrome.app").exists():
            cmd.extend(["-a", "Google Chrome"])
        subprocess.run([*cmd, url], check=True)
    else:
        import webbrowser

        webbrowser.open(url)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--port", type=int, default=DEFAULT_PORT)
    p.add_argument("--profile", type=Path, default=PROFILE)
    p.add_argument("--no-ai", action="store_true")
    p.add_argument("--open", action="store_true")
    args = p.parse_args()
    os.umask(0o077)
    if not shutil.which("tmux"):
        sys.exit("找不到 tmux。请先安装 tmux。")
    address = f"{HOST}:{args.port}"
    url = f"http://{address}/"
    try:
        s = ThreadingHTTPServer((HOST, args.port), Handler)
    except OSError:
        if args.open:
            with urllib.request.urlopen(url + "health", timeout=3) as r:
                if json.load(r).get("application") == "nh-cn-v1":
                    show(url)
                    return
        raise
    s.address = address
    s.lock = threading.Lock()
    s.token = secrets.token_hex(24)
    s.game = Adventure(args.profile, ai=not args.no_ai)
    print(
        "NetHack in Words · NetHack 5.0.0  " + url + "\n请在浏览器中操作。结束时先存档，再关闭这个终端窗口。",
        flush=True,
    )
    if args.open:
        show(url)
    try:
        s.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        s.server_close()


if __name__ == "__main__":
    main()
