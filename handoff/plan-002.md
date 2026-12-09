# Plan: 002 — Local web console for the bridge

- Branch: `fde/002-web-console` (checked out from `main` @ `4af0f9d`)
- Status: **done** — implemented, verified in a real browser, and handed off.
- Task: `TASKS/002-web-console.md` (8 acceptance criteria).
- Constraint: no new dependencies; stdlib HTTP server; the pure `convert()` core
  stays untouched and I/O-free.

## 1. Goal (one sentence)

Ship an optional, good-looking browser console that turns a pasted HL7
`ORU^R01` message into the exact `convert()` Bundle and renders the result —
with typed rejections and zero PHI in the access log — using only the Python
standard library.

## 2. Decisions

1. **Server: `http.server.ThreadingHTTPServer`.** No Flask/FastAPI. `HTTP/1.1`
   with an explicit `Content-Length` on every response; `daemon_threads` so
   Ctrl+C is instant.
2. **UI: hand-written HTML/CSS/JS in `static/`.** No build step, no CDN. CSP is
   `default-src 'self'`, so there is no inline `<script>` or `style=` attribute;
   all client behaviour lives in `app.js`.
3. **Two entry points.** `web.py` at the repo root inserts `src/` on
   `sys.path` and calls the package `main()`, so `python web.py` works from a
   fresh checkout without installing. `python -m bridge.webapp` works when
   `src` is already on `PYTHONPATH`.
4. **API surface is minimal.** `GET /api/health`, `GET /api/samples`,
   `POST /api/convert`, plus `/static/*`. Everything else 404s as JSON.
5. **Summary is server-side.** `summarise_bundle()` reduces the FHIR Bundle to
   the handful of fields the UI needs (patient, report, observations, counts),
   so the client never re-implements mapping logic.
6. **Errors stay typed.** A `ConversionError` becomes HTTP 422 with the same
   `code`/`message`; the client adds a plain-language hint per code. Malformed
   JSON is 400, a missing `Content-Length` is 411, and more than 1 MiB is 413
   (connection closed).
7. **Editor highlighting is decorative and bounded.** A transparent `<textarea>`
   sits over a `<pre>` mirror; highlighting is skipped above 200k characters and
   uses `textContent`/DOM nodes only, never `innerHTML`.
8. **Samples are synthetic and one is invalid.** `basic` (2 observations, one
   high flag), `abnormal` (H/L/L metabolic panel), and `rejected` (NM value with
   no OBX-6 unit) so the error path is one click away.
9. **Tests reuse `create_server(port=0)`.** Each test binds an ephemeral port,
   runs the threaded server, and talks to it over real HTTP.

## 3. Files

**New**

- `web.py` — convenience launcher.
- `src/bridge/webapp/__init__.py` — exports `create_server`, `main`,
  `summarise_bundle`.
- `src/bridge/webapp/__main__.py` — `python -m bridge.webapp`.
- `src/bridge/webapp/server.py` — server, routes, limits, security headers,
  PHI-free access log, `summarise_bundle`, CLI.
- `src/bridge/webapp/samples.py` — three synthetic ORU^R01 samples.
- `src/bridge/webapp/static/index.html` — layout, tabs, editor, result views.
- `src/bridge/webapp/static/app.css` — dark theme, animated background, layout,
  responsive table.
- `src/bridge/webapp/static/app.js` — API client, highlighter, renderers, tabs,
  copy/download, keyboard shortcut.
- `src/bridge/webapp/static/favicon.svg` — icon.
- `tests/test_webapp.py` — 14 tests.
- `TASKS/002-web-console.md`, `handoff/plan-002.md`, `handoff/handoff-002.md`.

**Edited**

- `README.md` — TOC entry, `## Web console` section, project tree, test count.

**Unchanged**

- `src/bridge/parser.py`, `src/bridge/converter.py`, `src/bridge/errors.py` —
  the console is a thin adapter over `convert()`.

## 4. Test list (`tests/test_webapp.py`)

1. Health route shape.
2. Samples route returns usable, non-empty messages.
3. Index is served with security headers.
4. Static CSS is served and contains `--bg`.
5. Static JS is served with the right content type.
6. Convert returns the expected Bundle and summary counts.
7. Summary details match the sample (patient, MRN, codes, flag, range).
8. Second sample summary (gender, report code, three flags, unit).
9. Invalid sample → 422 with `MISSING_UNIT`.
10. Empty message → 422 with `EMPTY_MESSAGE`.
11. Invalid JSON → 400 `INVALID_JSON`.
12. Missing `message` field → 400 `INVALID_REQUEST`.
13. Oversized body → 413 `PAYLOAD_TOO_LARGE`.
14. Unknown route → 404; traversal (`/static/../server.py`) → 404; access log
    contains no message content or patient identifiers.

## 5. Non-goals

MLLP, persistence, auth, multi-user hosting, FHIR-server posting, editing the
clinical rules, fetching external LOINC/UCUM tables.
