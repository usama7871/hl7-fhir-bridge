# 003: Easy use and easy access

Make the console practical for everyday work and easy to run anywhere, without
adding dependencies or changing the converter.

## Acceptance criteria

1. Open `.hl7` files from disk, drag one or many onto the page, or paste anywhere.
   One file loads the editor; several convert as a batch.
2. Batch API: `POST /api/convert-batch` with
   `{ "messages": [{ "name": "a.hl7", "message": "…" }] }` returns per-item
   successes/errors. Maximum 50 items; the 1 MiB request cap still applies.
3. Batch UI: per-file status chips, click a chip to inspect that Bundle, and
   download all successful Bundles as one JSON file.
4. Session history: the last 8 successful conversions from the current tab,
   replayable in one click, stored in `sessionStorage` only.
5. In-app API help with the endpoint list and a copyable `curl` command.
6. Installable package: `pip install .` provides `hl7-fhir-console`, and the
   wheel ships the static UI files as package data.
7. `Dockerfile` builds and serves the console; docs publish it to `127.0.0.1`.
8. `pytest -q` and `ruff check .` stay green; no new runtime dependencies.

## Out of scope

Authentication, multi-user hosting, cloud deployment, MLLP, persistence, changes
to the clinical conversion rules.
