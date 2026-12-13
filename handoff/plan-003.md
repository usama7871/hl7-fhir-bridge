# Plan: 003 — Easy use and easy access

- Branch: `fde/002-web-console` (continues the console work; task 002 is merged to `main`)
- Status: **done** — implemented, verified in a real browser, and packaged.
- Task: `TASKS/003-easy-access.md`.

## 1. Goal

Turn the console from a one-message viewer into a day-to-day tool: accept files,
convert several at once, keep recent work, expose the API in-app, and make it
installable and runnable with one command or one container.

## 2. Decisions

1. **Batch is a separate endpoint.** `POST /api/convert-batch` returns HTTP 200
   with per-item `{ok, bundle|error}` results, so one bad file does not hide the
   rest. Envelope problems (missing list, >50 items, bad item shape) are 400.
2. **Shared limits.** The existing 1 MiB body cap applies to the whole batch; the
   UI stops at 900 KiB of files to leave room for JSON overhead and caps at 50.
3. **No new dependencies.** Client-side `File.text()`, `DataTransfer`, `dialog`,
   and `sessionStorage` cover upload, drag-and-drop, dialogs, and history.
4. **History is per tab.** `sessionStorage` keeps the last 8 successful single
   conversions. Batch items are not stored because the server never returns the
   submitted messages; the editor text is the source of truth.
5. **Installability.** Add a setuptools build, a `hl7-fhir-console` script, and
   `package-data` for `static/*`. `python web.py` remains the no-install path.
6. **Docker binds `0.0.0.0` inside the container** (required for port mapping)
   but the docs publish to `127.0.0.1`. The console stays unauthenticated, so
   exposing it is explicitly discouraged.
7. **Version 0.2.0** across `pyproject.toml`, the server payload, and the UI.

## 3. Files

**Changed**

- `src/bridge/webapp/server.py` — `MAX_BATCH_ITEMS`, body helper, batch handler,
  version bump.
- `src/bridge/webapp/static/index.html` — Open/History/API controls, batch strip,
  drop overlay, API and history dialogs.
- `src/bridge/webapp/static/app.js` — file intake, batch rendering/selection,
  history, dialogs, copyable curl, keyboard shortcuts.
- `src/bridge/webapp/static/app.css` — batch chips, drop overlay, dialog sheets,
  narrow-screen header fix.
- `tests/test_webapp.py` — 5 batch tests (19 console tests total).
- `pyproject.toml` — build system, version, entry point, package data.
- `.gitignore`, `README.md` — build artifacts and feature/run docs.

**New**

- `Dockerfile`, `.dockerignore`
- `TASKS/003-easy-access.md`, this plan, `handoff/handoff-003.md`

## 4. Test list

- Batch: mixed success/rejection, default names, non-empty list required, 50-item
  cap, item shape validation.
- Existing single-message, limits, traversal, summary, and log tests still pass.
- Manual browser: drag/drop single + multi, batch chip selection, error state,
  history dialog, API dialog, `Ctrl+O`, responsive header.
- Packaging: build wheel, install into a clean venv, run `hl7-fhir-console`, fetch
  `/` and `/static/app.css` from the installed package.
