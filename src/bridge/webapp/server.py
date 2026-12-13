"""Local, zero-dependency web console for the HL7 -> FHIR bridge.

Standard library only. Binds to loopback by default, serves the static UI and a
small JSON API in front of :func:`bridge.convert`. The access log never contains
message content, patient name, DOB or MRN - only method, path, status, duration.
"""

from __future__ import annotations

import argparse
import json
import sys
import threading
import time
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

from ..converter import convert
from ..errors import ConversionError
from .samples import SAMPLE_MESSAGES

APP_NAME = "HL7 -> FHIR console"
APP_VERSION = "0.2.0"
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8765
MAX_BODY_BYTES = 1024 * 1024
MAX_BATCH_ITEMS = 50

STATIC_DIR = (Path(__file__).resolve().parent / "static").resolve()

CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".svg": "image/svg+xml",
    ".json": "application/json; charset=utf-8",
    ".ico": "image/x-icon",
}

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Content-Security-Policy": (
        "default-src 'self'; img-src 'self' data:; style-src 'self'; "
        "script-src 'self'; connect-src 'self'; base-uri 'none'; "
        "form-action 'none'; frame-ancestors 'none'"
    ),
}


def _concept(concept: object) -> dict[str, object]:
    if not isinstance(concept, dict):
        return {"code": None, "display": None, "system": None}
    coding = concept.get("coding")
    first: dict = {}
    if isinstance(coding, list) and coding and isinstance(coding[0], dict):
        first = coding[0]
    return {
        "code": first.get("code"),
        "display": first.get("display") or concept.get("text"),
        "system": first.get("system"),
    }


def _patient_mrn(resource: dict) -> str | None:
    identifiers = resource.get("identifier") or []
    if not isinstance(identifiers, list):
        return None
    for identifier in identifiers:
        if not isinstance(identifier, dict):
            continue
        type_text = ((identifier.get("type") or {}).get("text") or "").upper()
        if type_text == "MR":
            return identifier.get("value")
    for identifier in identifiers:
        if isinstance(identifier, dict) and identifier.get("value"):
            return identifier["value"]
    return None


def _range_summary(reference_range: dict) -> dict[str, object]:
    low = reference_range.get("low")
    high = reference_range.get("high")
    low = low if isinstance(low, dict) else {}
    high = high if isinstance(high, dict) else {}
    return {
        "low": low.get("value"),
        "high": high.get("value"),
        "unit": low.get("unit") or high.get("unit"),
        "text": reference_range.get("text"),
    }


def _observation_summary(resource: dict) -> dict[str, object]:
    quantity = resource.get("valueQuantity")
    quantity = quantity if isinstance(quantity, dict) else {}
    value = quantity.get("value")
    if value is None:
        value = resource.get("valueString")

    interpretation = resource.get("interpretation")
    flag = None
    if isinstance(interpretation, list) and interpretation:
        flag = _concept(interpretation[0]).get("code")

    ranges = resource.get("referenceRange")
    reference = None
    if isinstance(ranges, list) and ranges and isinstance(ranges[0], dict):
        reference = _range_summary(ranges[0])

    return {
        "id": resource.get("id"),
        "code": _concept(resource.get("code")),
        "value": value,
        "unit": quantity.get("unit"),
        "flag": flag,
        "status": resource.get("status"),
        "range": reference,
    }


def _patient_summary(resource: dict) -> dict[str, object]:
    names = resource.get("name")
    name = names[0] if isinstance(names, list) and names else {}
    name = name if isinstance(name, dict) else {}
    given = " ".join(part for part in (name.get("given") or []) if part)
    family = name.get("family") or ""
    display = " ".join(part for part in (given, family) if part) or "Unknown patient"
    return {
        "id": resource.get("id"),
        "display": display,
        "gender": resource.get("gender"),
        "birthDate": resource.get("birthDate"),
        "mrn": _patient_mrn(resource),
    }


def _report_summary(resource: dict) -> dict[str, object]:
    return {
        "id": resource.get("id"),
        "status": resource.get("status"),
        "code": _concept(resource.get("code")),
        "effectiveDateTime": resource.get("effectiveDateTime"),
    }


def summarise_bundle(bundle: dict) -> dict[str, object]:
    """Build the UI view-model from a FHIR transaction Bundle."""
    entries = bundle.get("entry") or []
    counts: dict[str, int] = {}
    patient = None
    report = None
    observations: list[dict[str, object]] = []

    for entry in entries:
        resource = entry.get("resource") if isinstance(entry, dict) else None
        if not isinstance(resource, dict):
            continue
        resource_type = resource.get("resourceType")
        if not isinstance(resource_type, str):
            continue
        counts[resource_type] = counts.get(resource_type, 0) + 1
        if resource_type == "Patient":
            patient = _patient_summary(resource)
        elif resource_type == "DiagnosticReport":
            report = _report_summary(resource)
        elif resource_type == "Observation":
            observations.append(_observation_summary(resource))

    observations.sort(key=lambda obs: str(obs.get("id") or ""))

    return {
        "bundleType": bundle.get("type"),
        "total": len(entries),
        "counts": counts,
        "patient": patient,
        "report": report,
        "observations": observations,
    }


def _elapsed_ms(started: float) -> float:
    return round((time.perf_counter() - started) * 1000, 2)


def format_access_log(method: str, path: str, status: int, elapsed_ms: float) -> str:
    """PHI-free access log line: no headers, query string or message content."""
    return f"[web] {method} {path} {status} {elapsed_ms:.0f}ms"


class BridgeHTTPServer(ThreadingHTTPServer):
    """Threaded server carrying the console's request limits."""

    daemon_threads = True
    allow_reuse_address = True

    def __init__(
        self,
        address: tuple[str, int],
        handler: type[BaseHTTPRequestHandler],
        *,
        max_body: int = MAX_BODY_BYTES,
        quiet: bool = False,
    ) -> None:
        self.max_body = max_body
        self.quiet = quiet
        super().__init__(address, handler)


class BridgeRequestHandler(BaseHTTPRequestHandler):
    """Routes the console UI and JSON API."""

    server: BridgeHTTPServer
    server_version = f"HL7FHIRBridge/{APP_VERSION}"
    protocol_version = "HTTP/1.1"

    def do_GET(self) -> None:
        self._handle("GET")

    def do_POST(self) -> None:
        self._handle("POST")

    def log_message(self, format: str, *args: object) -> None:
        # Silence the default per-request stderr line; _handle logs a PHI-free one.
        return

    def _handle(self, method: str) -> None:
        started = time.perf_counter()
        status = int(HTTPStatus.INTERNAL_SERVER_ERROR)
        path = urlsplit(self.path).path
        try:
            status = self._route(method, path)
        except (BrokenPipeError, ConnectionResetError):
            return
        except Exception:  # noqa: BLE001 - return a generic error, never a traceback
            status = self._send_json(
                HTTPStatus.INTERNAL_SERVER_ERROR,
                {
                    "ok": False,
                    "error": {"code": "INTERNAL_ERROR", "message": "Unexpected server error"},
                },
            )
        finally:
            if not self.server.quiet:
                line = format_access_log(method, path, status, _elapsed_ms(started))
                print(line, file=sys.stderr, flush=True)

    def _route(self, method: str, path: str) -> int:
        if path in ("/", "/index.html"):
            if method != "GET":
                return self._method_not_allowed()
            return self._serve_file(STATIC_DIR / "index.html", cache="no-store")

        if path == "/api/health":
            if method != "GET":
                return self._method_not_allowed()
            return self._send_json(
                HTTPStatus.OK,
                {"ok": True, "service": "hl7-fhir-bridge-web", "version": APP_VERSION},
            )

        if path == "/api/samples":
            if method != "GET":
                return self._method_not_allowed()
            return self._send_json(HTTPStatus.OK, {"ok": True, "samples": SAMPLE_MESSAGES})

        if path == "/api/convert":
            if method != "POST":
                return self._method_not_allowed()
            return self._handle_convert()

        if path == "/api/convert-batch":
            if method != "POST":
                return self._method_not_allowed()
            return self._handle_convert_batch()

        if path.startswith("/static/"):
            if method != "GET":
                return self._method_not_allowed()
            return self._serve_static(path)

        return self._not_found()

    def _handle_convert(self) -> int:
        started = time.perf_counter()

        payload, error_status = self._read_json_body()
        if error_status is not None:
            return error_status

        message = payload.get("message") if isinstance(payload, dict) else None
        if not isinstance(message, str):
            return self._fail(
                HTTPStatus.BAD_REQUEST, "INVALID_REQUEST", "Field 'message' must be a string"
            )

        try:
            bundle = convert(message)
        except ConversionError as exc:
            return self._send_json(
                HTTPStatus.UNPROCESSABLE_ENTITY,
                {
                    "ok": False,
                    "error": {"code": exc.code, "message": exc.message},
                    "meta": {"durationMs": _elapsed_ms(started)},
                },
            )

        summary = summarise_bundle(bundle)
        return self._send_json(
            HTTPStatus.OK,
            {
                "ok": True,
                "bundle": bundle,
                "summary": summary,
                "meta": {
                    "durationMs": _elapsed_ms(started),
                    "messageChars": len(message),
                    "resources": len(bundle.get("entry") or []),
                },
            },
        )

    def _read_json_body(self) -> tuple[object, int | None]:
        """Read and decode the request body, or send the matching error response."""
        raw_length = self.headers.get("Content-Length")
        if raw_length is None:
            return None, self._fail(
                HTTPStatus.LENGTH_REQUIRED, "LENGTH_REQUIRED", "Content-Length header required"
            )
        try:
            length = int(raw_length)
        except ValueError:
            return None, self._fail(
                HTTPStatus.BAD_REQUEST, "INVALID_REQUEST", "Invalid Content-Length"
            )
        if length < 0:
            return None, self._fail(
                HTTPStatus.BAD_REQUEST, "INVALID_REQUEST", "Invalid Content-Length"
            )
        if length > self.server.max_body:
            self.close_connection = True
            return None, self._fail(
                HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
                "PAYLOAD_TOO_LARGE",
                f"Message exceeds the {self.server.max_body} byte limit",
            )

        body = self.rfile.read(length)
        try:
            payload = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return None, self._fail(
                HTTPStatus.BAD_REQUEST, "INVALID_JSON", "Request body must be valid JSON"
            )
        return payload, None

    def _handle_convert_batch(self) -> int:
        started = time.perf_counter()

        payload, error_status = self._read_json_body()
        if error_status is not None:
            return error_status

        items = payload.get("messages") if isinstance(payload, dict) else None
        if not isinstance(items, list) or not items:
            return self._fail(
                HTTPStatus.BAD_REQUEST,
                "INVALID_REQUEST",
                "Field 'messages' must be a non-empty list",
            )
        if len(items) > MAX_BATCH_ITEMS:
            return self._fail(
                HTTPStatus.BAD_REQUEST,
                "INVALID_REQUEST",
                f"At most {MAX_BATCH_ITEMS} messages per batch",
            )

        prepared: list[tuple[str, str]] = []
        for index, item in enumerate(items):
            if not isinstance(item, dict) or not isinstance(item.get("message"), str):
                return self._fail(
                    HTTPStatus.BAD_REQUEST,
                    "INVALID_REQUEST",
                    f"messages[{index}] must be an object with a string 'message'",
                )
            name = item.get("name", f"message {index + 1}")
            if not isinstance(name, str):
                return self._fail(
                    HTTPStatus.BAD_REQUEST,
                    "INVALID_REQUEST",
                    f"messages[{index}].name must be a string",
                )
            prepared.append((name.strip() or f"message {index + 1}", item["message"]))

        results: list[dict[str, object]] = []
        succeeded = 0
        for name, message in prepared:
            item_started = time.perf_counter()
            meta = {"durationMs": _elapsed_ms(item_started), "messageChars": len(message)}
            try:
                bundle = convert(message)
            except ConversionError as exc:
                results.append(
                    {
                        "name": name,
                        "ok": False,
                        "error": {"code": exc.code, "message": exc.message},
                        "meta": meta,
                    }
                )
            else:
                results.append(
                    {
                        "name": name,
                        "ok": True,
                        "bundle": bundle,
                        "summary": summarise_bundle(bundle),
                        "meta": {**meta, "resources": len(bundle.get("entry") or [])},
                    }
                )
                succeeded += 1

        return self._send_json(
            HTTPStatus.OK,
            {
                "ok": True,
                "results": results,
                "meta": {
                    "count": len(results),
                    "succeeded": succeeded,
                    "failed": len(results) - succeeded,
                    "durationMs": _elapsed_ms(started),
                },
            },
        )

    def _serve_static(self, path: str) -> int:
        relative = unquote(path[len("/static/") :])
        if not relative or "\x00" in relative:
            return self._not_found()
        candidate = (STATIC_DIR / relative).resolve()
        if not candidate.is_relative_to(STATIC_DIR) or not candidate.is_file():
            return self._not_found()
        return self._serve_file(candidate)

    def _serve_file(self, path: Path, cache: str = "public, max-age=300") -> int:
        try:
            data = path.read_bytes()
        except OSError:
            return self._fail(
                HTTPStatus.SERVICE_UNAVAILABLE,
                "UI_UNAVAILABLE",
                "Console assets are missing from this installation",
            )
        content_type = CONTENT_TYPES.get(path.suffix.lower(), "application/octet-stream")
        return self._send_bytes(HTTPStatus.OK, data, content_type, cache=cache)

    def _send_json(self, status: HTTPStatus | int, payload: dict) -> int:
        data = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        return self._send_bytes(status, data, "application/json; charset=utf-8")

    def _send_bytes(
        self,
        status: HTTPStatus | int,
        data: bytes,
        content_type: str,
        cache: str = "no-store",
    ) -> int:
        self.send_response(int(status))
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", cache)
        for name, value in SECURITY_HEADERS.items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(data)
        return int(status)

    def _fail(self, status: HTTPStatus | int, code: str, message: str) -> int:
        return self._send_json(
            status, {"ok": False, "error": {"code": code, "message": message}}
        )

    def _not_found(self) -> int:
        return self._fail(HTTPStatus.NOT_FOUND, "NOT_FOUND", "Unknown route")

    def _method_not_allowed(self) -> int:
        return self._fail(
            HTTPStatus.METHOD_NOT_ALLOWED, "METHOD_NOT_ALLOWED", "Method not allowed"
        )


def create_server(
    host: str = DEFAULT_HOST,
    port: int = DEFAULT_PORT,
    *,
    max_body: int = MAX_BODY_BYTES,
    quiet: bool = False,
) -> BridgeHTTPServer:
    """Create (but do not start) the console server."""
    return BridgeHTTPServer(
        (host, port), BridgeRequestHandler, max_body=max_body, quiet=quiet
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m bridge.webapp",
        description="Serve the HL7 -> FHIR console on localhost.",
    )
    parser.add_argument("--host", default=DEFAULT_HOST, help="Bind address (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="Port (default: 8765)")
    parser.add_argument("--no-browser", action="store_true", help="Do not open a browser")
    parser.add_argument("--quiet", action="store_true", help="Disable request logging")
    args = parser.parse_args(argv)

    try:
        httpd = create_server(args.host, args.port, quiet=args.quiet)
    except OSError as exc:
        print(f"[web] cannot bind {args.host}:{args.port}: {exc}", file=sys.stderr)
        return 2

    host, port = httpd.server_address[:2]
    display_host = "127.0.0.1" if host in ("0.0.0.0", "::", "") else host
    url = f"http://{display_host}:{port}/"

    print(f"{APP_NAME} {APP_VERSION}")
    print(f"[web] serving {url} (Ctrl+C to stop)")
    if not args.no_browser:
        threading.Timer(0.6, webbrowser.open, args=(url,)).start()

    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n[web] stopped", file=sys.stderr)
    finally:
        httpd.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
