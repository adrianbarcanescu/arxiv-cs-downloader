import json
import logging
import secrets
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from arxivdl.app import PROJECT_ROOT
from arxivdl.categories import CATEGORIES
from arxivdl.config import LOCAL_HOST, ConfigError, save_limit
from arxivdl.lock import AlreadyRunning

UI_DIR = PROJECT_ROOT / "ui"
STATIC = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/ui/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/ui/style.css": ("style.css", "text/css; charset=utf-8"),
}
SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
    "Content-Security-Policy": (
        "default-src 'self'; script-src 'self'; style-src 'self'; "
        "img-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'"
    ),
}
MAX_BODY_BYTES = 4096
SOCKET_TIMEOUT_SECONDS = 10
TOKEN_PLACEHOLDER = b"__ARXIVDL_TOKEN__"

log = logging.getLogger("arxivdl")


class RequestError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def build_status(app, queue):
    config = app.config
    scheduler = app.scheduler(queue)
    decision = scheduler.decide(app.now())
    tranche = scheduler.tranche()
    runner = app.runner
    stats = queue.category_stats(config.categories)
    return {
        "mode": decision.mode,
        "allowed": decision.allowed,
        "remaining_seconds": round(decision.remaining_seconds),
        "awaiting_approval": decision.awaiting_approval,
        "continuous": decision.continuous or scheduler.is_continuous(),
        "tranche": {
            "active": tranche["active"],
            "used_seconds": round(tranche["used_seconds"]),
            "total_seconds": config.tranche_minutes * 60,
        },
        "night": {
            "start": config.night_start.strftime("%H:%M"),
            "end": config.night_end.strftime("%H:%M"),
        },
        "blocked": queue.get_setting("blocked"),
        "harvest_failed": queue.get_setting("harvest_failed", {}),
        "worker_alive": app.thread is not None and app.thread.is_alive(),
        "last_action": runner.last_action if runner else "",
        "last_detail": runner.last_detail if runner else "",
        "last_error": app.error or (runner.last_error if runner else ""),
        "cap": config.per_category_limit,
        "pdf_interval_seconds": config.pdf_interval_seconds,
        "categories": [
            {"code": code, "name": CATEGORIES[code], **stats[code]}
            for code in config.categories
        ],
        "estimate": queue.estimate(
            config.categories, config.per_category_limit, config.pdf_interval_seconds
        ),
    }


def _set_limit(app, queue, body):
    value = body.get("value")
    if not isinstance(value, int) or isinstance(value, bool):
        raise RequestError(400, "plafonul trebuie sa fie un intreg")
    try:
        save_limit(app.config_path, value)
    except ConfigError as exc:
        raise RequestError(400, str(exc)) from exc
    config = app.reload_config()
    for category in config.categories:
        queue.apply_cap(category, config.per_category_limit)


def _clear_block(app, queue, body):
    queue.set_setting("blocked", None)


def _retry_failed(app, queue, body):
    queue.retry_failed(app.config.per_category_limit)


ACTIONS = {
    "/api/approve": lambda app, queue, body: app.scheduler(queue).approve(),
    "/api/pause": lambda app, queue, body: app.scheduler(queue).pause(),
    "/api/continuous": lambda app, queue, body: app.scheduler(queue).start_continuous(),
    "/api/limit": _set_limit,
    "/api/clear-block": _clear_block,
    "/api/retry-failed": _retry_failed,
}


class Handler(BaseHTTPRequestHandler):
    server_version = "arxivdl"
    sys_version = ""
    timeout = SOCKET_TIMEOUT_SECONDS

    @property
    def app(self):
        return self.server.app

    def log_message(self, format, *args):
        log.debug("http %s", format % args)

    def _allowed_hosts(self):
        port = self.server.server_address[1]
        return {f"{LOCAL_HOST}:{port}", f"localhost:{port}"}

    def _send(self, status, body, content_type):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        for name, value in SECURITY_HEADERS.items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, status, data):
        self._send(status, json.dumps(data).encode("utf-8"), "application/json; charset=utf-8")

    def _check_host(self):
        if self.headers.get("Host") not in self._allowed_hosts():
            raise RequestError(403, "host nepermis")

    def _check_post(self):
        token = self.headers.get("X-Arxivdl", "")
        if not secrets.compare_digest(token.encode("utf-8"), self.server.token.encode("ascii")):
            raise RequestError(403, "token de sesiune invalid")
        if not self.headers.get("Content-Type", "").startswith("application/json"):
            raise RequestError(403, "Content-Type trebuie sa fie application/json")
        origin = self.headers.get("Origin")
        if origin is not None and origin not in {f"http://{h}" for h in self._allowed_hosts()}:
            raise RequestError(403, "origine nepermisa")

    def _read_body(self):
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError as exc:
            raise RequestError(400, "Content-Length invalid") from exc
        if not 0 <= length <= MAX_BODY_BYTES:
            raise RequestError(413, "corp prea mare")
        raw = self.rfile.read(length) if length else b"{}"
        try:
            body = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise RequestError(400, "JSON invalid") from exc
        if not isinstance(body, dict):
            raise RequestError(400, "JSON trebuie sa fie obiect")
        return body

    def _handle(self, method):
        try:
            self._check_host()
            if method == "GET":
                self._get()
            else:
                self._post()
        except RequestError as exc:
            self._json(exc.status, {"error": str(exc)})
        except Exception:
            log.exception("eroare server")
            self._json(500, {"error": "eroare interna"})

    def _get(self):
        if self.path in STATIC:
            name, content_type = STATIC[self.path]
            body = (UI_DIR / name).read_bytes()
            if name == "index.html":
                body = body.replace(TOKEN_PLACEHOLDER, self.server.token.encode("ascii"))
            self._send(200, body, content_type)
            return
        if self.path == "/api/status":
            queue = self.app.open_queue()
            try:
                self._json(200, build_status(self.app, queue))
            finally:
                queue.close()
            return
        raise RequestError(404, "negasit")

    def _post(self):
        self._check_post()
        body = self._read_body()
        if self.path == "/api/shutdown":
            self._json(200, {"stopping": True})
            threading.Thread(target=self.server.stop_all, daemon=True).start()
            return
        action = ACTIONS.get(self.path)
        if action is None:
            raise RequestError(404, "negasit")
        queue = self.app.open_queue()
        try:
            action(self.app, queue, body)
            self._json(200, build_status(self.app, queue))
        finally:
            queue.close()

    def do_GET(self):
        self._handle("GET")

    def do_POST(self):
        self._handle("POST")


class AppServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, app, port):
        super().__init__((LOCAL_HOST, port), Handler)
        self.app = app
        self.token = secrets.token_urlsafe(32)

    def stop_all(self):
        self.app.stop()
        self.shutdown()


def make_server(app, port=None):
    return AppServer(app, app.config.server_port if port is None else port)


def serve(app, open_browser=True):
    url = f"http://{LOCAL_HOST}:{app.config.server_port}/"
    try:
        app.start()
    except AlreadyRunning:
        if open_browser:
            webbrowser.open(url)
        raise
    try:
        server = make_server(app)
    except OSError:
        app.stop()
        raise

    def watch():
        app.finished.wait()
        server.shutdown()

    threading.Thread(target=watch, daemon=True).start()
    log.info("server pornit la %s", url)
    if open_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        app.stop()
    return 0
