"""Private-network inference worker. No filesystem paths in requests.

ThreadingHTTPServer so /health stays responsive during a long inference,
but a lock serialises inference itself: one model run at a time.
Readiness is real, not just MODEL being set: qlib must import its
baseline dependencies, chronos weights must exist and match the pinned
SHA256 (mini.verify_weights). A successful check is cached for the
process lifetime (weights are a read-only mount); a failed check is
cached briefly so health polling cannot re-hash a ~93MB file in a loop.
"""
import json
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

MODEL = os.environ.get("MODEL", "")
_infer_lock = threading.Lock()
_ready_lock = threading.Lock()
_ready_cache = {"ok": None, "detail": "", "checked_at": 0.0}
_READY_FAILURE_TTL = 60.0


def _check_ready():
    """(ok, detail). Raises nothing; detail is a short operator hint."""
    if MODEL == "qlib":
        try:
            import baseline  # noqa: F401
            import lightgbm  # noqa: F401
            import qlib  # noqa: F401
        except Exception as exc:
            return False, f"qlib dependencies not importable ({type(exc).__name__})"
        return True, "qlib/lightgbm importable"
    if MODEL == "chronos":
        try:
            import mini

            mini.verify_weights()
        except Exception as exc:
            return False, str(exc)[:200]
        return True, "chronos weights present, SHA256 verified"
    return False, "unknown_worker"


def readiness():
    with _ready_lock:
        cache = _ready_cache
        if cache["ok"]:
            return True, cache["detail"]
        if cache["ok"] is False and \
                time.monotonic() - cache["checked_at"] < _READY_FAILURE_TTL:
            return False, cache["detail"]
        ok, detail = _check_ready()
        cache.update(ok=ok, detail=detail, checked_at=time.monotonic())
        return ok, detail


def _formal_research_blocked():
    # D02-B-C01-R1: formal research is BLOCKED. The private worker
    # refuses inference unless a future owner-approved stage sets
    # QUANT_FORMAL_RESEARCH_ENABLED=true in the worker environment;
    # compose.quant.yml does not set it, so the deployed boundary
    # cannot bypass the C01 service-layer gate. Pure-math predict()
    # assets are retained for unit tests, never auto-executed here.
    return os.environ.get("QUANT_FORMAL_RESEARCH_ENABLED", "").strip().lower() \
        not in ("1", "true", "yes", "on")


def infer(request):
    if _formal_research_blocked():
        raise PermissionError(
            "FORMAL_RESEARCH_BLOCKED: worker inference disabled "
            "(D02-B-C01-R1)")
    if MODEL == "qlib":
        from baseline import predict
    elif MODEL == "chronos":
        from mini import predict
    else:
        raise ValueError("unknown worker")
    if not isinstance(request, dict):
        raise ValueError("request must be an object")
    started = time.monotonic()
    with _infer_lock:  # one inference at a time; health threads unaffected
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
            return self.reply(503, {"worker": MODEL, "ready": False,
                                    "error": "unknown_worker"})
        ok, detail = readiness()
        if not ok:
            return self.reply(503, {"worker": MODEL, "ready": False,
                                    "error": "not_ready", "detail": detail})
        self.reply(200, {"worker": MODEL, "ready": True, "detail": detail})

    def do_POST(self):
        if self.path != "/infer":
            return self.reply(404, {})
        if _formal_research_blocked():
            return self.reply(403, {"error": "formal_research_blocked",
                                    "detail": "FORMAL_RESEARCH_BLOCKED: "
                                              "worker inference disabled "
                                              "(D02-B-C01-R1)"})
        try:
            size = int(self.headers.get("Content-Length", 0))
            if not 0 < size <= 8_000_000:
                raise ValueError()
            data = json.loads(self.rfile.read(size))
            self.reply(200, infer(data))
        except PermissionError as exc:
            self.reply(403, {"error": "formal_research_blocked",
                             "detail": str(exc)[:200]})
        except (ValueError, KeyError, TypeError) as exc:
            self.reply(422, {"error": "input_rejected", "detail": str(exc)[:200]})
        except RuntimeError as exc:
            if str(exc).startswith("inference_unavailable"):
                self.reply(503, {"error": "inference_unavailable", "detail": str(exc)[:200]})
            else:
                print("worker error", type(exc).__name__, str(exc)[:300].replace(chr(10), " "), flush=True)
                self.reply(503, {"error": "inference_failed"})
        except Exception as exc:
            print("worker error", type(exc).__name__, str(exc)[:300].replace(chr(10), " "), flush=True)
            self.reply(503, {"error": "inference_failed"})


class Server(ThreadingHTTPServer):
    daemon_threads = True


if __name__ == "__main__":
    Server(("0.0.0.0", 8080), Handler).serve_forever()
