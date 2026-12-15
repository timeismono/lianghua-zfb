"""One synchronous inference at a time on a private network. No filesystem paths in requests."""
import json
import os
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

MODEL = os.environ.get("MODEL", "")


def infer(request):
    if MODEL == "qlib":
        from baseline import predict
    elif MODEL == "chronos":
        from mini import predict
    else:
        raise ValueError("unknown worker")
    if not isinstance(request, dict):
        raise ValueError("request must be an object")
    started = time.monotonic()
    result = predict(request)
    if not isinstance(result, dict):
        raise RuntimeError("inference_unavailable: worker returned a non-object result")
    result["elapsed_ms"] = round(1000 * (time.monotonic() - started), 2)
    return result


class Handler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(15)

    def reply(self, status, data):
        raw = json.dumps(data, allow_nan=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        if self.path != "/health":
            return self.reply(404, {})
        if MODEL not in ("qlib", "chronos"):
            return self.reply(503, {"worker": MODEL, "error": "unknown_worker"})
        self.reply(200, {"worker": MODEL})

    def do_POST(self):
        if self.path != "/infer":
            return self.reply(404, {})
        try:
            size = int(self.headers.get("Content-Length", 0))
            if not 0 < size <= 8_000_000:
                raise ValueError()
            data = json.loads(self.rfile.read(size))
            self.reply(200, infer(data))
        except (ValueError, KeyError, TypeError) as exc:
            self.reply(422, {"error": "input_rejected", "detail": str(exc)[:200]})
        except RuntimeError as exc:
            if str(exc).startswith("inference_unavailable"):
                self.reply(503, {"error": "inference_unavailable", "detail": str(exc)[:200]})
            else:
                print("worker error", type(exc).__name__, flush=True)
                self.reply(503, {"error": "inference_failed"})
        except Exception as exc:
            print("worker error", type(exc).__name__, flush=True)
            self.reply(503, {"error": "inference_failed"})


if __name__ == "__main__":
    HTTPServer(("0.0.0.0", 8080), Handler).serve_forever()
