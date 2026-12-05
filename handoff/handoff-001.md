# Handoff: 001

- Status: done

## What changed (files)
- `src/bridge/errors.py` — typed `ConversionError(code, message)`.
- `src/bridge/parser.py` — pure HL7 v2.5.1 ORU^R01 parser: terminators (`\r`, `\r\n`, `\n`, mixed), MSH-1/MSH-2 encoding chars, escape decoding (`\F\ \S\ \T\ \R\ \E\`), segment/field/component/repetition handling, MSH/PID/OBR/OBX extraction, strict validation.
- `src/bridge/converter.py` — pure `convert(message: str) -> dict`: FHIR R4 `transaction` Bundle (1 Patient, 1 DiagnosticReport, N Observation), value mapping, interpretation/status/range, `ConversionError` on any invalid input, no partial bundle, PHI-free logging.
- `src/bridge/__init__.py` — exports `convert`, `ConversionError`.
- `tests/test_converter.py` — 60 tests covering AC1–AC10 plus safety edge cases (terminators, custom encoding chars/field separator, escapes, typed errors, no partial bundle, PHI-free logs, transaction references).
- `handoff/plan-001.md`, `handoff/CONTINUE.md` — SCOPE phase artifacts.
- `handoff/handoff-001.md` — this file.

Commits on `fde/001-oru-to-fhir` (not pushed):
- `ad6e99f` 001: add failing converter tests
- `28d6089` 001: implement ORU^R01 to FHIR R4 converter
- `3d5fbf9` 001: harden error boundary and AC10 logging
- `cc40882` 001: reject ambiguous OBX-6 unit encoding
- `5bdda59` 001: fix transaction references and reject non-finite numerics

## Decisions made and why
Plan §2 Option A defaults were used; the four items flagged for sign-off were **confirmed by the human** (marked **[CONFIRMED]**):
1. **[CONFIRMED] DiagnosticReport.status**: `corrected` if any OBX-11 is `C`, else `preliminary` if any `P`, else `final` when all are `F` (C > P > F).
2. **[CONFIRMED] Transaction references**: resources created in the same transaction are referenced by `fullUrl` (`urn:uuid:…`), not by `Patient/1` / `Observation/1`. Fixed during REVIEW (see below). `request.method = POST`, `request.url = <ResourceType>`.
3. **LOINC**: require OBX-3.3/OBR-4.3 == `LN` and a non-empty code; no external LOINC table validation (none shipped).
4. **UCUM**: require non-empty OBX-6 on NM; set `system = http://unitsofmeasure.org`, `code = unit`; no external UCUM table validation.
5. **OBX-8 empty/absent**: omit `interpretation`; unknown non-empty flag rejects.
6. **OBX-5 empty**: reject.
7. **N = 0 OBX**: reject (`NO_OBSERVATIONS`).
8. **[CONFIRMED: keep strict]** Unknown/extra segments (e.g. `NTE`, `Zxx`) and duplicate `PID`/`OBR`: reject.
9. **[CONFIRMED: keep strict]** Repetitions (`~`) in single-valued fields: reject; componented OBX-6 units: reject.
10. **Unknown escapes** beyond `\F\ \S\ \T\ \R\ \E\`: reject.
11. **[CONFIRMED: keep placeholder]** Patient: PID-3 identifier (value + assigning authority + type), PID-5 name, PID-7 birthDate, PID-8 gender (`M/F/O/U`). `identifier.system` = `urn:id:<assigning authority>` (e.g. `urn:id:NORTHVALE`), a synthetic placeholder to be replaced before go-live.
12. **DiagnosticReport**: OBR-4 code, OBR-2/OBR-3 identifiers, OBR-7 `effectiveDateTime`, `subject`, `result`.
13. **OBX-7 range**: numeric `lo-hi` → `referenceRange.low/high` with OBX-6 unit; otherwise omit low/high and keep `text`; `low > high` rejects.
14. **[CONFIRMED: keep strict]** Timestamps: normalize 14-digit (and 12-/8-digit) HL7 forms to FHIR `dateTime`/`date`; reject timezone-offset and fractional-second forms.
15. **Error codes**: own stable vocabulary (`EMPTY_MESSAGE`, `MISSING_MSH`, `BAD_ENCODING`, `UNKNOWN_SEGMENT`, `DUPLICATE_SEGMENT`, `NO_OBSERVATIONS`, `UNSUPPORTED_MESSAGE`, `UNSUPPORTED_VERSION`, `BAD_ESCAPE`, `BAD_REPETITION`, `MISSING_CODE`, `UNSUPPORTED_CODING_SYSTEM`, `AMBIGUOUS_UNIT`, `MISSING_UNIT`, `EMPTY_VALUE`, `INVALID_NUMBER`, `INVALID_STATUS`, `MISSING_STATUS`, `INVALID_INTERPRETATION`, `INVALID_RANGE`, `INVALID_SEX`, `INVALID_DATE`, `INVALID_DATETIME`, `INTERNAL_ERROR`, …). Error messages contain field names/indices only — no name/DOB/MRN.
- **Logging (AC10)**: only failures are logged, with `control_id` (MSH-10, or `unknown` if unparsed) and the error code. Success emits no log line, so only MSH-10 + error codes can ever appear.
- **Safety boundary**: `convert` also catches unexpected exceptions and converts them to `ConversionError("INTERNAL_ERROR", …)` so a typed error is always raised and no partial bundle is returned. `from None` avoids chaining PHI-bearing context.

## Test + lint output (pasted, not summarized)
```
$ python -m pytest -q
............................................................             [100%]
60 passed in 0.30s

$ python -m ruff check .
All checks passed!
```
Note: bare `pytest` / `ruff` are not on PATH on this machine (pip installed the scripts to `C:\Users\AST\AppData\Roaming\Python\Python314\Scripts`). `python -m pytest` / `python -m ruff` are the exact equivalents and were used. Add that directory to PATH if the bare commands are required.

## Review findings
**BLOCKING (fixed)**
- `src/bridge/converter.py:69` (pre-fix) — transaction references used `Patient/1` / `Observation/1`, which point at server-assigned ids that do not exist yet. Now references use the entry `fullUrl` (`urn:uuid:…`) via `_ref()`, so `DiagnosticReport.subject/result` and `Observation.subject` resolve inside the transaction. Verified in the rendered fixture bundle.

**NON-BLOCKING**
- `src/bridge/parser.py:32` — `REQUIRED_SEGMENTS` is unused (dead constant). Harmless.
- `src/bridge/parser.py:116` — MSH fields are split without escape awareness (MSH-2 declares the escape char, so this is intentional). An escaped field separator inside an MSH field would mis-split; low risk.
- `src/bridge/parser.py:229` — **[CONFIRMED: keep strict]** repetitions in single-valued fields are rejected.
- `src/bridge/parser.py:335` — **[CONFIRMED: keep strict]** componented OBX-6 (e.g. `g/dL^g/dL^UCUM`) is rejected as ambiguous.
- `src/bridge/converter.py:174` — **[CONFIRMED: Option A]** `DiagnosticReport.status` is derived from OBX-11 (C > P > F).
- `src/bridge/converter.py:104` — **[CONFIRMED: keep placeholder]** Patient identifier `system` is `urn:id:<assigning authority>`; synthetic-only, replace before go-live.
- `src/bridge/converter.py:371` — **[CONFIRMED: keep strict]** timestamps with timezone offsets / fractional seconds are rejected (only 8/12/14-digit forms accepted).
- `src/bridge/converter.py:84` — `fullUrl` UUIDs are deterministic (stable, test-friendly), not random UUID4s. Unique per resource type + id.
- `src/bridge/parser.py:61` — **[CONFIRMED: keep strict]** segment allowlist rejects `NTE`/`Zxx`.

## Known gaps / out-of-scope ideas
- MLLP networking, persistence, ADT/ORM messages, FHIR server posting (task out-of-scope).
- No external LOINC/UCUM table validation; only coding-system + non-empty checks.
- No multi-message/batch input; one message per `convert` call.
- No `Observation.category`, `issued`, `dataAbsentReason`, `meta.profile`, or billing fields.
- No `NTE`/`Zxx` handling, no partial-segment recovery, no retry/caching.
- `id` is retained on resources in a POST transaction (servers normally assign ids); references do not depend on it.
- No changes to `pyproject.toml`, `opencode.json`, agent definitions, or `AGENTS.md`.

## Risks for the human to check
Resolved by human confirmation (see Decisions above):
- **DiagnosticReport.status derivation** — confirmed Option A (C > P > F across OBX-11).
- **Reference style** — confirmed `urn:uuid` fullUrl + POST transaction shape.
- **Strict rejection** of `NTE`/`Zxx`, componented OBX-6, repeated OBX-8/PID-3, and timezone/fractional timestamps — confirmed as intended.
- **Patient identity** — confirmed to keep the synthetic placeholder `urn:id:NORTHVALE` for now; swap in the real URI/OID before production.
Remaining:
- **No LOINC/UCUM membership validation** — a valid-looking but wrong code/unit will pass; upstream validation or a curated table is needed for clinical safety.
- **Python version**: machine runs 3.14.5; project targets 3.11+. Code uses only 3.11-compatible syntax.
- **PATH**: bare `pytest`/`ruff` unavailable; use `python -m pytest` / `python -m ruff` or fix PATH.
- **CRLF**: fixtures are read as text; parser handles `\r`, `\r\n`, `\n` and mixed terminators (tested).
- **PHI discipline**: logs and error messages were reviewed and contain no name/DOB/MRN; tests assert this.
- Branch `fde/001-oru-to-fhir` is local only; not pushed (per rules).
