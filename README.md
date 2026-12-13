# HL7 v2.5.1 ORU^R01 → FHIR R4 Bridge

A small, dependency-free Python library that converts a single HL7 v2.5.1 **ORU^R01**
(observation result) message into a **FHIR R4 `transaction` Bundle** containing:

- 1 × `Patient`
- 1 × `DiagnosticReport`
- N × `Observation`

The converter is a **pure function** — it performs no network, disk, or database I/O.
It either returns a complete Bundle or raises a typed `ConversionError`; it **never**
returns a partial Bundle.

> **Synthetic data only.** All fixtures use invented patients/values. Never feed real
> PHI into tests or examples.

---

## Table of contents

1. [Highlights](#highlights)
2. [Requirements](#requirements)
3. [Installation](#installation)
4. [Quick start](#quick-start)
5. [Web console](#web-console)
6. [Project structure](#project-structure)
7. [How it works](#how-it-works)
8. [HL7 → FHIR mapping](#hl7--fhir-mapping)
9. [Validation and rejection rules](#validation-and-rejection-rules)
10. [Error codes](#error-codes)
11. [Logging and PHI](#logging-and-phi)
12. [Testing](#testing)
13. [Linting](#linting)
14. [Configuration](#configuration)
15. [Limitations and out of scope](#limitations-and-out-of-scope)
16. [Confirmed design decisions](#confirmed-design-decisions)
17. [Contributing / workflow](#contributing--workflow)

---

## Highlights

- **Pure core** — `convert(message: str) -> dict` with no I/O side effects.
- **Strict by design** — unknown segments, codes, units, statuses, flags, and
  ambiguous encodings are rejected rather than guessed or silently dropped.
- **Typed errors** — every failure raises `ConversionError` with a stable, PHI-free
  `code` (see [Error codes](#error-codes)).
- **No partial output** — a malformed message can never produce a Bundle.
- **PHI-safe logging** — only the message control ID (`MSH-10`) and error code are logged.
- **Stdlib only** at runtime; `pytest` and `ruff` are the only dev dependencies.
- **Browser console included** — `python web.py` (or `hl7-fhir-console` after install)
  opens a local UI with drag-and-drop files, batch conversion, and session history
  ([details](#web-console)).
- **Deterministic output** — resource `fullUrl`s are stable, so tests and diffs are reproducible.

---

## Requirements

| Requirement | Version / notes |
|---|---|
| Python | **3.11+** (code is written to 3.11 syntax) |
| Runtime deps | None — Python standard library only |
| Dev deps | `pytest`, `ruff` |
| OS | Any (developed on Windows; no OS-specific code) |

The converter expects **HL7 v2.5.1** and **ORU^R01** only. Other versions or message
types are rejected with `UNSUPPORTED_VERSION` / `UNSUPPORTED_MESSAGE`.

---

## Installation

The project uses a standard `setuptools` build. You can install it (which adds the
`hl7-fhir-console` command) or run it straight from `src/` without installing.

### Install the console command

```bash
python -m pip install .
hl7-fhir-console
```

For development, `python -m pip install -e .` installs the same command in editable
mode. The console serves the same UI as `python web.py`.

### Work from the checkout (no install)

Create a virtual environment and install only the dev tools:

### Windows (PowerShell)

```powershell
cd D:\agent\hl7-fhir-bridge
python -m venv .venv
.\.venv\Scripts\Activate.ps1

python -m pip install --upgrade pip
python -m pip install pytest ruff
```

### macOS / Linux

```bash
cd /path/to/hl7-fhir-bridge
python3 -m venv .venv
source .venv/bin/activate

python -m pip install --upgrade pip
python -m pip install pytest ruff
```

### Verify the install

```bash
python -m pytest -q
python -m ruff check .
```

Expected (79 tests):

```text
........................................................................ [ 91%]
.......                                                                  [100%]
79 passed in 0.30s
All checks passed!
```

> **Windows note:** if `pytest` / `ruff` are not on `PATH` (common when pip installs
> to the user scripts directory), use `python -m pytest` and `python -m ruff`.

---

## Quick start

Because the package lives under `src/`, add `src` to `PYTHONPATH` before importing.

### PowerShell

```powershell
$env:PYTHONPATH = "src"
```

### macOS / Linux

```bash
export PYTHONPATH=src
```

### Convert a message

```python
import json
from pathlib import Path

from bridge import ConversionError, convert

message = Path("tests/fixtures/oru_basic.hl7").read_text(encoding="utf-8")

try:
    bundle = convert(message)
except ConversionError as exc:
    # exc.code is stable and PHI-free; exc.message describes the field.
    print(f"conversion failed: {exc.code}: {exc.message}")
else:
    print(json.dumps(bundle, indent=2))
```

Or as a one-liner from the repo root:

```powershell
$env:PYTHONPATH = "src"
python -c "from pathlib import Path; from bridge import convert; import json; print(json.dumps(convert(Path('tests/fixtures/oru_basic.hl7').read_text()), indent=2))"
```

### Sample input

`tests/fixtures/oru_basic.hl7`:

```hl7
MSH|^~\&|LIS|NORTHVALE|EMR|NORTHVALE|20260115083000||ORU^R01|MSG0001|P|2.5.1
PID|1||SYN000123^^^NORTHVALE^MR||DOE^JANE^^^||19800101|F
OBR|1|ORD001|FIL001|718-7^Hemoglobin [Mass/volume] in Blood^LN|||20260115080000
OBX|1|NM|718-7^Hemoglobin^LN||13.5|g/dL|12.0-16.0|N|||F
OBX|2|NM|6690-2^Leukocytes^LN||11.8|10*3/uL|4.0-11.0|H|||F
```

### Sample output (abridged)

```json
{
  "resourceType": "Bundle",
  "type": "transaction",
  "entry": [
    {
      "fullUrl": "urn:uuid:50617469-656e-442f-8100-000000000000",
      "resource": {
        "resourceType": "Patient",
        "id": "1",
        "identifier": [
          { "value": "SYN000123", "type": { "text": "MR" }, "system": "urn:id:NORTHVALE" }
        ],
        "name": [{ "family": "DOE", "given": ["JANE"] }],
        "birthDate": "1980-01-01",
        "gender": "female"
      },
      "request": { "method": "POST", "url": "Patient" }
    },
    {
      "fullUrl": "urn:uuid:44696167-6e6f-4374-8963-5265706f7274",
      "resource": {
        "resourceType": "DiagnosticReport",
        "id": "1",
        "status": "final",
        "code": {
          "coding": [
            { "system": "http://loinc.org", "code": "718-7", "display": "Hemoglobin [Mass/volume] in Blood" }
          ],
          "text": "Hemoglobin [Mass/volume] in Blood"
        },
        "subject": { "reference": "urn:uuid:50617469-656e-442f-8100-000000000000" },
        "result": [
          { "reference": "urn:uuid:..." },
          { "reference": "urn:uuid:..." }
        ]
      },
      "request": { "method": "POST", "url": "DiagnosticReport" }
    },
    {
      "fullUrl": "urn:uuid:...",
      "resource": {
        "resourceType": "Observation",
        "id": "1",
        "status": "final",
        "code": {
          "coding": [{ "system": "http://loinc.org", "code": "718-7", "display": "Hemoglobin" }],
          "text": "Hemoglobin"
        },
        "subject": { "reference": "urn:uuid:50617469-656e-442f-8100-000000000000" },
        "valueQuantity": {
          "value": 13.5,
          "unit": "g/dL",
          "system": "http://unitsofmeasure.org",
          "code": "g/dL"
        },
        "interpretation": [
          { "coding": [{ "system": "http://terminology.hl7.org/CodeSystem/v3-ObservationInterpretation", "code": "N" }] }
        ],
        "referenceRange": [
          {
            "low":  { "value": 12.0, "unit": "g/dL", "system": "http://unitsofmeasure.org", "code": "g/dL" },
            "high": { "value": 16.0, "unit": "g/dL", "system": "http://unitsofmeasure.org", "code": "g/dL" }
          }
        ]
      },
      "request": { "method": "POST", "url": "Observation" }
    }
  ]
}
```

References use each entry's `urn:uuid` `fullUrl`, so they resolve **within** the
transaction (the server has not assigned ids yet).

---

## Web console

A zero-dependency browser UI ships with the project. It is a thin adapter over
`convert()` — same rules, same errors, no new packages to install.

```powershell
python web.py
# opens http://127.0.0.1:8765/ in your browser
```

After `pip install .` the same server is available as a command:

```bash
hl7-fhir-console --port 9000 --no-browser
```

The module form works too, as long as `src` is on `PYTHONPATH`:

```powershell
$env:PYTHONPATH = "src"
python -m bridge.webapp
```

What it does:

- Syntax-highlighted HL7 editor with line numbers and three synthetic samples
  (one is rejected on purpose so the error state is easy to inspect).
- **Open, drop, or paste** — open `.hl7` files, drag one or many onto the page, or
  paste anywhere. One file loads the editor; several convert as a batch.
- **Batch results** — per-file status chips, click any file to inspect its Bundle,
  and download every successful Bundle as one JSON file (up to 50 files).
- **Session history** — recent conversions in `sessionStorage`, replayed in one
  click. Nothing is written to disk.
- **API help** — an in-app dialog lists the endpoints and copies a ready-to-run
  `curl` command.
- Convert with the button or `Ctrl`/`Cmd` + `Enter`; open files with `Ctrl`/`Cmd` + `O`.
- **Overview** — patient, diagnostic report, resource counts, and an observation
  table with H/L flags and reference ranges.
- **Bundle** — collapsible tree of the transaction Bundle.
- **Raw** — pretty JSON with copy and download.
- Typed error panel using the same `code` / `message` from `ConversionError`,
  plus a short hint. No partial bundle is ever returned.

API:

| Endpoint | Purpose |
|---|---|
| `GET /api/health` | Service name and version. |
| `GET /api/samples` | Bundled synthetic samples. |
| `POST /api/convert` | `{ "message": "…" }` → bundle, summary, timing. |
| `POST /api/convert-batch` | `{ "messages": [{ "name": "a.hl7", "message": "…" }] }` → per-item results. |

### Run with Docker

```bash
docker build -t hl7-fhir-bridge .
docker run --rm -p 127.0.0.1:8765:8765 hl7-fhir-bridge
```

The container binds `0.0.0.0` internally; publish it to `127.0.0.1` as shown so it
stays reachable only from your machine.

Safety defaults:

- Binds to `127.0.0.1` only. No telemetry, no external assets, no CDN.
- Strict CSP (`default-src 'self'`), `nosniff`, and no inline script or style.
- The access log prints method, path, status, and duration only — never message
  content, patient name, DOB, or MRN.
- 1 MiB request cap, JSON only, static paths cannot escape `static/`, and batch
  requests stop at 50 messages.
- The console is unauthenticated by design. Do not expose it to a network or feed
  it real PHI.

The console is optional: `bridge.convert` remains the only conversion entry
point, and the core stays pure and I/O-free.

---

## Project structure

```text
hl7-fhir-bridge/
├── AGENTS.md                     # Single source of truth for agent workflow and hard rules
├── CLAUDE.md                     # Pointer to AGENTS.md (Claude Code entry point)
├── README.md                     # This file
├── opencode.json                 # OpenCode permissions (blocks push / hard reset / rm)
├── pyproject.toml                # Python metadata, setuptools build, pytest + ruff config
├── .gitignore                    # Ignores __pycache__, .venv, .pytest_cache, .ruff_cache
├── web.py                        # Launcher: `python web.py` -> local console
├── Dockerfile                    # Container image for the console
├── .dockerignore                 # Keeps tests, docs, and caches out of the image
│
├── src/
│   └── bridge/                   # The library (import as `bridge`)
│       ├── __init__.py           # Public API: exports `convert`, `ConversionError`
│       ├── errors.py             # Typed `ConversionError(code, message)`
│       ├── parser.py             # Pure HL7 v2.5.1 ORU^R01 parser
│       ├── converter.py          # Pure HL7 → FHIR R4 Bundle converter + logging
│       └── webapp/               # Optional console (standard library only)
│           ├── server.py         # Routing, JSON API, batch endpoint, static files, CLI
│           ├── samples.py        # Synthetic samples (one invalid on purpose)
│           └── static/           # index.html, app.css, app.js, favicon.svg
│
├── tests/
│   ├── fixtures/
│   │   └── oru_basic.hl7         # Synthetic 2-observation ORU^R01 fixture
│   ├── test_converter.py         # 60 tests covering AC1–AC10 and safety edge cases
│   └── test_webapp.py            # 19 tests: API, batch, limits, traversal guard, summary
│
├── TASKS/
│   ├── 001-oru-to-fhir.md        # Task definition and acceptance criteria
│   ├── 002-web-console.md        # Task definition: local web console
│   └── 003-easy-access.md        # Files, batch, history, packaging, Docker
│
├── handoff/
│   ├── TEMPLATE.md               # Handoff template
│   ├── CONTINUE.md               # Session continuation prompt
│   ├── plan-001.md               # SCOPE phase: plan, decisions, test list, non-goals
│   ├── handoff-001.md            # HANDOFF phase: decisions, output, gaps, risks
│   ├── plan-002.md               # SCOPE phase for the web console
│   ├── handoff-002.md            # HANDOFF phase for the web console
│   ├── plan-003.md               # SCOPE phase for easy use/access
│   └── handoff-003.md            # HANDOFF phase for easy use/access
│
└── .opencode/
    └── agent/
        ├── discovery.md          # Discovery-phase agent instructions
        ├── implementer.md        # Implement-phase agent instructions
        └── reviewer.md           # Review-phase agent instructions
```

### Module responsibilities

| File | Responsibility |
|---|---|
| `src/bridge/__init__.py` | Re-exports the public surface: `convert`, `ConversionError`. |
| `src/bridge/errors.py` | `ConversionError(code, message)`; validates both are non-empty strings. |
| `src/bridge/parser.py` | Terminator normalization, MSH-1/MSH-2 encoding chars, segment/field/component/repetition splitting, escape decoding, MSH/PID/OBR/OBX extraction and strict validation. |
| `src/bridge/converter.py` | Builds the FHIR `transaction` Bundle, maps values/status/interpretation/ranges, derives `DiagnosticReport.status`, logs failures, and wraps unexpected exceptions as `INTERNAL_ERROR`. |
| `src/bridge/webapp/server.py` | Stdlib HTTP server: routes, JSON API, static serving, PHI-free access log, request limits. |
| `src/bridge/webapp/samples.py` | Three synthetic samples for the console (the third is rejected on purpose). |
| `tests/test_converter.py` | Behavioral tests for parsing, mapping, errors, logging, and transaction references. |
| `tests/test_webapp.py` | Console tests: routes, 400/413/422 paths, traversal guard, bundle summary, PHI-free log. |

---

## How it works

```
message: str
   │
   ▼
parse_message()            # src/bridge/parser.py
   │  - normalize \r\n, \r, \n
   │  - read MSH-1 / MSH-2 encoding chars
   │  - split segments, fields, components, repetitions
   │  - decode \F\ \S\ \T\ \R\ \E\
   │  - validate MSH/PID/OBR/OBX
   ▼
ParsedMessage (dataclass)
   │
   ▼
_build_bundle()            # src/bridge/converter.py
   │  - Patient
   │  - Observation × N
   │  - DiagnosticReport (references Observations)
   │  - wrap in transaction Bundle with urn:uuid fullUrls
   ▼
dict (FHIR R4 Bundle)   or   ConversionError
```

### Parsing details

- Accepts segment terminators `\r\n`, `\r`, and `\n`, including mixed input.
- Reads encoding characters from **MSH-1** (field separator) and **MSH-2**
  (component, repetition, escape, subcomponent). All five must be distinct.
- Honors escaped delimiters: `\F\` → `|`, `\S\` → `^`, `\T\` → `&`, `\R\` → `~`,
  `\E\` → `\`. Unknown or unterminated escapes are rejected.
- Rejects unexpected repetitions in single-valued fields.
- Only segments `MSH`, `PID`, `OBR`, `OBX` are allowed; exactly one `MSH`, `PID`,
  `OBR` is required, and at least one `OBX` is required.

### Conversion details

- Emits `Bundle.type = "transaction"`.
- Each entry has `fullUrl = urn:uuid:<stable-uuid>` and
  `request = { "method": "POST", "url": "<ResourceType>" }`.
- `DiagnosticReport.subject`, `DiagnosticReport.result`, and `Observation.subject`
  reference the `urn:uuid` fullUrls.
- Numeric (`NM`) values become `valueQuantity` with a UCUM `system`.
- String (`ST`) values become `valueString`.
- Any other `OBX-2` type is rejected (`UNSUPPORTED_OBX2`).

---

## HL7 → FHIR mapping

| HL7 field | FHIR target | Notes |
|---|---|---|
| `MSH-9` | message type/trigger | Must be `ORU^R01`. |
| `MSH-10` | (logging only) | Message control ID; never stored in the Bundle. |
| `MSH-12` | — | Must be `2.5.1`. |
| `PID-3` | `Patient.identifier` | `.1` → `value`; `.4` → `system` = `urn:id:<authority>`; `.5` → `type.text`. |
| `PID-5` | `Patient.name` | `.1` → `family`; `.2` → `given[0]`. |
| `PID-7` | `Patient.birthDate` | `YYYYMMDD` → `YYYY-MM-DD`. |
| `PID-8` | `Patient.gender` | `M`→`male`, `F`→`female`, `O`→`other`, `U`→`unknown`. |
| `OBR-2` | `DiagnosticReport.identifier` | `system` = `urn:id:placer-order`. |
| `OBR-3` | `DiagnosticReport.identifier` | `system` = `urn:id:filler-order`. |
| `OBR-4` | `DiagnosticReport.code` | LOINC (`LN`) required. |
| `OBR-7` | `DiagnosticReport.effectiveDateTime` | Normalized to FHIR `dateTime`. |
| `OBX-2` | value type | `NM` → `valueQuantity`; `ST` → `valueString`; else reject. |
| `OBX-3` | `Observation.code` | LOINC (`LN`) required. |
| `OBX-5` | `Observation.value[x]` | Empty value rejected. |
| `OBX-6` | unit | Required for `NM`; mapped to UCUM `system` + `code`. |
| `OBX-7` | `Observation.referenceRange` | Numeric `lo-hi` → `low`/`high`; otherwise `text`. |
| `OBX-8` | `Observation.interpretation` | `N/H/L/HH/LL` → v3 ObservationInterpretation; empty omitted. |
| `OBX-11` | `Observation.status` | `F`→`final`, `P`→`preliminary`, `C`→`corrected`. |
| `OBX-11` (all) | `DiagnosticReport.status` | Derived `C > P > F` (see below). |

### `DiagnosticReport.status` derivation

FHIR requires a status but the task only pins `Observation.status` from `OBX-11`.
This bridge derives the report status across all observations:

| Any `OBX-11` | Derived `DiagnosticReport.status` |
|---|---|
| `C` present | `corrected` |
| else `P` present | `preliminary` |
| else all `F` | `final` |

Ordering is **C > P > F**. Mixed statuses are allowed.

---

## Validation and rejection rules

The converter is intentionally strict. It **rejects** (never guesses, defaults, or
silently drops) the following:

- Empty input, or input not starting with `MSH`.
- Message types other than `ORU^R01`, versions other than `2.5.1`.
- Encoding characters that are missing, not exactly 4, or not distinct.
- Unknown segments (e.g. `NTE`, `Zxx`) and duplicate `PID`/`OBR`.
- Zero `OBX` segments.
- Repetitions (`~`) in single-valued fields.
- Componented `OBX-6` units (e.g. `g/dL^g/dL^UCUM`) — treated as ambiguous.
- Unknown or unterminated escape sequences.
- Missing/invalid LOINC code or coding system other than `LN`.
- `NM` values with missing/empty units, or non-numeric/non-finite values.
- Unsupported `OBX-2` value types.
- Unknown `OBX-8` flags; unknown/empty `OBX-11` statuses.
- Reference ranges where `low > high`.
- Timestamps with timezone offsets or fractional seconds; only 8-, 12-, and
  14-digit HL7 date/time forms are accepted.
- Invalid administrative sex in `PID-8`.

If any check fails, no Bundle is returned.

---

## Error codes

All failures raise `ConversionError`, which exposes:

```python
exc.code     # stable, machine-readable, PHI-free
exc.message  # human-readable, field/index-level, PHI-free
```

| Category | Codes |
|---|---|
| Message / structure | `EMPTY_MESSAGE`, `MISSING_MSH`, `BAD_MSH`, `BAD_ENCODING`, `UNKNOWN_SEGMENT`, `MISSING_SEGMENT`, `DUPLICATE_SEGMENT`, `MALFORMED_SEGMENT`, `NO_OBSERVATIONS`, `UNSUPPORTED_MESSAGE`, `UNSUPPORTED_VERSION` |
| Parsing | `BAD_ESCAPE`, `BAD_REPETITION`, `MISSING_CODE`, `UNSUPPORTED_CODING_SYSTEM`, `AMBIGUOUS_UNIT`, `MISSING_IDENTIFIER` |
| Patient | `INVALID_SEX`, `INVALID_DATE` |
| Observation | `UNSUPPORTED_OBX2`, `EMPTY_VALUE`, `MISSING_UNIT`, `INVALID_NUMBER`, `INVALID_INTERPRETATION`, `INVALID_RANGE`, `MISSING_STATUS`, `INVALID_STATUS` |
| DiagnosticReport | `INVALID_STATUS` |
| Timestamps | `INVALID_DATE`, `INVALID_DATETIME` |
| Safety boundary | `INTERNAL_ERROR` (unexpected exception converted to a typed error; no partial Bundle) |

---

## Logging and PHI

- Logger name: `bridge.converter` (standard library `logging`).
- **Failures** log exactly one line: `conversion_failed control_id=<MSH-10> code=<CODE>`.
  If the message cannot be parsed far enough to read `MSH-10`, `control_id=unknown`.
- **Success** emits no log line.
- Patient name, DOB, MRN, and other clinical values are **never** logged.
- Error messages reference field names/indices only (e.g. `OBX-2`), not patient data.

To see logs, configure logging in your application:

```python
import logging

logging.basicConfig(level=logging.ERROR)
```

---

## Testing

The suite has two files, 79 tests in total:

- `tests/test_converter.py` (60 tests) covers acceptance criteria AC1–AC10 plus
  edge cases (terminators, custom encoding characters, escapes, typed errors, no
  partial Bundle, PHI-free logs, transaction references).
- `tests/test_webapp.py` (19 tests) drives the console over real HTTP: routes,
  single and batch conversion, request limits (400/411/413/422), static traversal
  guard, bundle summary, and the PHI-free access log.

Run everything:

```bash
python -m pytest -q
```

Run a subset:

```bash
python -m pytest tests/test_converter.py -q
python -m pytest tests/test_converter.py -q -k "escape or terminator"
python -m pytest tests/test_converter.py -q -k "nm or quantity"
python -m pytest tests/test_webapp.py -q
```

Show verbose output:

```bash
python -m pytest -v
```

`pytest` is configured in `pyproject.toml` to use `src` on the import path and to
discover tests under `tests/`, so no manual `PYTHONPATH` is needed for tests.

---

## Linting

```bash
python -m ruff check .
```

Configuration (`pyproject.toml`):

```toml
[tool.ruff]
line-length = 100
```

Apply safe auto-fixes:

```bash
python -m ruff check . --fix
```

Both `pytest` and `ruff` must pass before a change is considered done.

---

## Configuration

`pyproject.toml`:

```toml
[project]
name = "hl7-fhir-bridge"
version = "0.2.0"
requires-python = ">=3.11"

[project.scripts]
hl7-fhir-console = "bridge.webapp.server:main"

[tool.setuptools.package-data]
"bridge.webapp" = ["static/*"]

[tool.pytest.ini_options]
pythonpath = ["src"]
testpaths = ["tests"]

[tool.ruff]
line-length = 100
```

There are no runtime settings, environment variables, or config files for the
converter itself. Behavior is fully determined by the input message.

Packaging metadata lives in `pyproject.toml`: the `hl7-fhir-console` command maps to
`bridge.webapp.server:main`, and the UI files under `static/` are shipped as package
data, so an installed wheel serves the full console.

---

## Limitations and out of scope

- **No LOINC/UCUM membership validation** — only coding-system (`LN`) and
  non-empty checks. A valid-looking but clinically wrong code/unit will pass;
  upstream validation or a curated table is required for clinical safety.
- **No I/O in the converter** — MLLP networking, persistence, database access, and
  FHIR server posting are out of scope. The optional console serves local HTTP on
  loopback only; it does not call external services.
- **Console is local and unauthenticated** — it binds to `127.0.0.1` and is meant
  for one developer on one machine. There is no login, multi-user support, TLS, or
  log persistence.
- **Batch limits** — up to 50 messages per request and 1 MiB total. Session history
  lives in the browser tab (`sessionStorage`) and disappears when the tab closes.
- **One message per result** — batch mode converts each message independently; it
  never merges messages into one Bundle.
- **Only ORU^R01 v2.5.1** — ADT, ORM, and other message types are unsupported.
- **No `NTE`/`Zxx` handling** — such segments cause rejection rather than being
  skipped.
- **No `Observation.category`, `issued`, `dataAbsentReason`, `meta.profile`, or
  billing fields.**
- **Placeholder patient identifier system** — `urn:id:<assigning authority>`
  (e.g. `urn:id:NORTHVALE`) is synthetic; replace with the real URI/OID before
  production.
- **Deterministic UUIDs** — `fullUrl`s are derived from resource type + logical
  id for reproducible tests, not random UUID4s. They are unique per resource.
- **Resource `id` retained on POST entries** — servers normally assign ids;
  references do not depend on the retained value.

---

## Confirmed design decisions

The following were explicitly confirmed by the project owner:

1. **`DiagnosticReport.status`** — derive `C > P > F` across `OBX-11` (Option A).
2. **Transaction references** — `urn:uuid` `fullUrl` + `POST` request entries.
3. **Strictness** — keep rejecting `NTE`/`Zxx`, componented `OBX-6`, repeated
   `OBX-8`/`PID-3`, and timezone/fractional timestamps.
4. **Patient identifier system** — keep the synthetic placeholder
   `urn:id:NORTHVALE` until go-live, then substitute the real URI/OID.

See `handoff/plan-001.md` and `handoff/handoff-001.md` for the full decision log,
review findings, and remaining risks.

---

## Contributing / workflow

This repository follows the phase workflow in [`AGENTS.md`](AGENTS.md):

1. **DISCOVERY** — read the task and repo; report constraints and unknowns.
2. **SCOPE** — write `handoff/plan-<id>.md`; stop for approval.
3. **IMPLEMENT** — tests first, then the smallest passing change.
4. **REVIEW** — review `git diff main`; fix blocking findings.
5. **HANDOFF** — write `handoff/handoff-<id>.md`.

Hard rules (abridged):

- Work only on branch `fde/<task-id>-<slug>`; **never commit to `main`**, **never push**.
- Never invent clinical mappings; reject unknown codes/units/statuses with a typed error.
- Synthetic data only.
- Logs contain `MSH-10` and error codes only — never patient name, DOB, or MRN.
- Do not claim done until `pytest -q` and `ruff check .` pass; paste the actual output
  in the handoff.

Run the gates before committing:

```bash
python -m pytest -q
python -m ruff check .
```
