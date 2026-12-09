# 002: Local web console for the bridge

Add an optional browser console so a human can paste an HL7 message, see the
converted FHIR R4 Bundle, and read a typed rejection — without adding
dependencies or changing the pure `convert()` core.

## Acceptance criteria

1. `python web.py` (or `python -m bridge.webapp` with `src` on `PYTHONPATH`)
   serves the console on `http://127.0.0.1:8765/` and exits cleanly on Ctrl+C.
   Flags: `--host`, `--port`, `--no-browser`, `--quiet`.
2. The UI is served from bundled static files (`index.html`, `app.css`,
   `app.js`, `favicon.svg`). No CDN, no inline script/style, no new packages.
3. `GET /api/health` → `{ok, service, version}`; `GET /api/samples` → at least
   two synthetic samples, one of which is rejected on purpose.
4. `POST /api/convert` with `{"message": "<hl7>"}` → `{ok, bundle, summary, meta}`
   where `bundle` is the unchanged `convert()` output and `summary` describes
   patient, report, and observations (code, value, unit, flag, range).
5. Rejections use the same typed codes as `ConversionError` with HTTP 422 and
   `{ok: false, error: {code, message}}`. Malformed JSON → 400; missing/oversized
   body → 411/413. No partial bundle is ever returned.
6. The console shows an editable, syntax-highlighted HL7 editor with line
   numbers, an Overview tab (cards + observation table), a collapsible Bundle
   tree, and Raw JSON with copy/download.
7. Safety: loopback bind by default, 1 MiB request cap, `Content-Length`
   required, static-path traversal guard, CSP + `nosniff`, and an access log that
   never includes message content, patient name, DOB, or MRN.
8. `pytest -q` and `ruff check .` stay green; the core stays I/O-free.

## Out of scope

MLLP networking, persistence, authentication, multi-user hosting, posting to a
FHIR server, editing the converter's clinical rules.
