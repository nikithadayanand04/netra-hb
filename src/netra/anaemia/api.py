"""Local, authenticated classification and de-identified summary API."""

from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from urllib.parse import parse_qs, urlsplit

from . import intake, rules
from .store import Filter, Store


def make_server(db, port=8670):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def respond(self, status, payload):
            body = json.dumps(payload, ensure_ascii=False).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def session(self):
            prefix, _, token = self.headers.get("Authorization", "").partition(" ")
            if prefix != "Bearer" or not token or len(token) > 120:
                raise PermissionError("A bearer session is required.")
            db.identity(token)
            return token

        def data(self):
            if self.headers.get_content_type() != "application/json":
                raise ValueError("Use application/json.")
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 8192:
                raise ValueError("Invalid request size.")
            self.connection.settimeout(5)
            result = json.loads(self.rfile.read(length))
            if not isinstance(result, dict):
                raise ValueError("Send a JSON object.")
            return result

        def do_GET(self):
            try:
                url = urlsplit(self.path)
                if url.path == "/health":
                    self.respond(200, {"status": "ok"})
                    return
                if url.path != "/api/summary":
                    self.respond(404, {"error": "Unknown endpoint."})
                    return
                token = self.session()
                params = {key: values[0] for key, values in parse_qs(url.query, max_num_fields=8).items()}
                demo = params.get("mode", "demo") == "demo"
                if params.get("mode", "demo") not in ("demo", "private"):
                    raise ValueError("Choose demo or private mode.")
                if demo:
                    intake.ensure_demo(db)
                start, end = (rules.iso_day(params[name], name).isoformat() if name in params else None for name in ("start", "end"))
                rows = Store(db, token, demo).aggregates(Filter(start=start, end=end, area=params.get("area")))
                self.respond(200, {"domain": "anaemia screening", "demo": demo, "screens": len(rows),
                                   "classification": dict(Counter(row["classification"] for row in rows))})
            except PermissionError as exc:
                self.respond(403, {"error": str(exc)})
            except (ValueError, TypeError, TimeoutError) as exc:
                self.respond(400, {"error": str(exc)})

        def do_POST(self):
            try:
                if self.path == "/api/session":
                    body = self.data()
                    if any(not isinstance(body.get(key), str) for key in ("username", "password")):
                        raise ValueError("Supply username and password strings.")
                    self.respond(200, {"token": db.login(body["username"], body["password"])})
                elif self.path == "/api/session/logout":
                    db.logout(self.session())
                    self.respond(200, {"status": "signed out"})
                elif self.path == "/api/classify":
                    self.session()
                    body = self.data()
                    body.setdefault("quality_confirmed", False)
                    result = rules.classify(**body)
                    self.respond(200, {"data": result.export()})
                else:
                    self.respond(404, {"error": "Unknown endpoint."})
            except PermissionError as exc:
                self.respond(403, {"error": str(exc)})
            except (ValueError, TypeError, TimeoutError) as exc:
                self.respond(400, {"error": str(exc)})

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)
