# Plan: 001 — Convert ORU^R01 to FHIR R4 Bundle

- Branch: `fde/001-oru-to-fhir` (checked out from `main` @ `0844748 FDE scaffold`)
- Status: **done** — implemented, reviewed, and handed off. The four open items in §2 were confirmed by the human; the confirmed answers are recorded inline below.
- Task: `TASKS/001-oru-to-fhir.md` (10 acceptance criteria).
- Owner phase: IMPLEMENT will use `@implementer`; REVIEW will use `@reviewer` on `git diff main`.

## 1. Goal (one sentence)
Implement the pure function `convert(message: str) -> dict` that parses an HL7 v2.5.1 `ORU^R01` message into a FHIR R4 `transaction` Bundle (1 Patient, 1 DiagnosticReport, N Observation), rejecting anything malformed/ambiguous with a typed `ConversionError` and never emitting a partial bundle.

## 2. Decisions needed before IMPLEMENT (BLOCKERS)
These are not pinned by the task file. Per hard rule, I will **not** invent a clinical mapping. Proposed defaults were recorded so work could continue; the four items flagged for sign-off were **confirmed by the human** (answers marked **[CONFIRMED]** below).

1. **DiagnosticReport.status (FHIR R4 required).** AC pins only OBX-11 → `Observation.status`. Source for `DiagnosticReport.status` is unspecified. **[CONFIRMED: Option A]**
   - Option A (confirmed): set `DiagnosticReport.status = "final"` when every OBX-11 is `F`; otherwise `"preliminary"` if any `P`; `"corrected"` if any `C` (most-severe-wins ordering F < P < C). Mixed flags still allowed.
   - Option B: require all OBX-11 identical; reject mixed messages.
   - Option C: constant `"final"` for any successfully parsed message.
2. **Reference / `fullUrl` mechanics in the transaction Bundle.** Only "DiagnosticReport.result references each Observation" is pinned. **[CONFIRMED: Option A, `urn:uuid` fullUrl + POST]**
   - Option A (confirmed): each entry gets `fullUrl = urn:uuid:<stable uuid>`; `request.method = POST`, `request.url = <ResourceType>`; all `subject`/`result` references use the referenced entry's `urn:uuid` fullUrl so they resolve inside the transaction.
   - Option B: no `fullUrl`/`request`, just `resource` + `reference` strings. (Less conformant to transaction.)
3. **LOINC validation.** No LOINC table shipped. AC says "Codes: LOINC in OBX-3 (coding system `LN`)".
   - Option A (recommended): require `OBX-3.3 == "LN"` and a non-empty `OBX-3.1` code; do **not** validate against an external LOINC table (none available); reject other coding systems / empty code.
4. **UCUM validation.** No UCUM table shipped.
   - Option A (recommended): require a **non-empty** OBX-6 unit on every NM value; set `system = "http://unitsofmeasure.org"`, `code = unit`; do **not** validate against an external UCUM table; reject missing/empty unit.
5. **OBX-8 empty/absent.** AC: "flags N/H/L/HH/LL → interpretation. Unknown flag → reject."
   - Option A (recommended): empty/absent OBX-8 → **omit** `interpretation` (not reject, since absence is not an unknown flag). Confirm.
   - Option B: treat empty as unknown → reject.
6. **OBX-5 empty value.** AC implies a value is present.
   - Option A (recommended): empty OBX-5 → reject (`EMPTY_VALUE`).
7. **N = 0 OBX.** Is an ORU with no observations "partial"?
   - Option A (recommended): reject (`NO_OBSERVATIONS`).
8. **Unknown/extra segments.** `NTE`, `Zxx`, duplicate `PID`/`OBR`. **[CONFIRMED: reject all]**
   - Option A (confirmed): reject on any segment not in {MSH, PID, OBR, OBX}; reject duplicate PID/OBR. (Never silently drop.)
9. **Repetitions (`~`) / extra components** in OBX-3, PID-3, etc. **[CONFIRMED: reject repetitions; reject componented OBX-6]**
   - Option A (confirmed): reject if a field that must be single-valued contains a repetition; reject unexpected subcomponents where not defined; reject componented OBX-6 units (e.g. `g/dL^g/dL^UCUM`).
10. **Unknown escape sequences** beyond `\F\ \S\ \T\ \R\ \E\`.
    - Option A (recommended): reject (`BAD_ESCAPE`).
11. **Patient mapping scope.** AC only requires 1 Patient. **[CONFIRMED: keep placeholder identifier system]**
    - Option A (confirmed): map PID-3 (identifier, assigning authority), PID-5 (name), PID-7 (birthDate), PID-8 (gender M/F/O/U → FHIR). Patient `identifier.system` remains the synthetic placeholder `urn:id:<assigning authority>` (e.g. `urn:id:NORTHVALE`); replace with the real URI/OID before go-live.
12. **DiagnosticReport mapping scope.** AC only requires 1 DiagnosticReport.
    - Option A (recommended): `code` from OBR-4 (LOINC LN), `subject→Patient`, `result→Observation[]`, `effectiveDateTime` from OBR-7 if present (passthrough normalized to FHIR dateTime), identifiers from OBR-2/OBR-3 if present.
13. **OBX-7 range unit & text.** 
    - Option A (recommended): low/high as `valueQuantity` with `unit`/`system` inherited from OBX-6; if `lo-hi` not strictly numeric (after trim) → omit low/high, set `referenceRange.text = raw OBX-7`. Reject range with `low > high`.
14. **Timestamps.** Passthrough vs normalize. **[CONFIRMED: reject timezone/fractional forms]**
    - Option A (confirmed): validate/normalize HL7 `YYYYMMDDHHMMSS` → FHIR `dateTime` (`YYYY-MM-DDTHH:MM:SS`); accept 8-/12-/14-digit forms; reject timezone offsets and fractional seconds; reject malformed.
15. **`ConversionError.code` vocabulary.** Own typed codes (not clinical mappings). List in implementation; keep PHI out of `message`.

If you confirm Option A across the board, IMPLEMENT proceeds without further blockers. Otherwise reply with overrides.

## 3. Scope (in / out)
**In:**
- `src/bridge/errors.py` — `ConversionError(code, message)` (typed exception).
- `src/bridge/parser.py` — pure parser: terminators, MSH-2 encoding chars, field/component/repetition/escape handling, segment split, validation of message type/version, structured `ParsedMessage`.
- `src/bridge/converter.py` — `convert(message: str) -> dict`: orchestrate parse → map → build Bundle; raise on any error; no partial output.
- `src/bridge/logging.py` (or inline) — stdlib `logging`, emits **MSH-10 + error code only**. No PHI.
- `tests/test_converter.py` (and `tests/test_parser.py` if split) — tests first, mapped to AC1–10 + edge cases.
- Possibly additional fixtures under `tests/fixtures/` (synthetic only).

**Out (per task + AGENTS):** MLLP networking, persistence, ADT/ORM, FHIR server posting, external LOINC/UCUM tables, patient demographics beyond PID, billing, multi-message files, non-ORU.

## 4. Implementation steps (IMPLEMENT phase)
1. Create branch `fde/001-oru-to-fhir` (done).
2. Write failing tests first (`tests/test_converter.py`) covering AC1–10 + edge cases in §6; run `pytest -q` (expect failures).
3. Implement `errors.py`.
4. Implement `parser.py` (terminators, encoding chars, escapes, segments, message type/version checks) with unit tests.
5. Implement `converter.py` mapping (Patient, DiagnosticReport, Observation[], Bundle transaction, references).
6. Implement logging (MSH-10 + code only).
7. Run `pytest -q` and `ruff check .`; iterate until green.
8. Keep diff minimal; no scope creep; record out-of-scope ideas in handoff.

## 5. Files to touch
- `src/bridge/__init__.py` — export `convert`, `ConversionError` (minimal).
- `src/bridge/errors.py` — new.
- `src/bridge/parser.py` — new.
- `src/bridge/converter.py` — new.
- `src/bridge/logging.py` — new (or fold into converter; prefer separate for testability).
- `tests/test_converter.py` — new.
- `tests/test_parser.py` — new (optional, if parser split).
- `tests/fixtures/*.hl7` — new synthetic fixtures only.
- `handoff/plan-001.md` — this file.
- `handoff/handoff-001.md` — written at HANDOFF phase.

No changes to `pyproject.toml`, `opencode.json`, agent definitions, or `AGENTS.md`.

## 6. Test list (tests first; mapped to acceptance criteria)
**AC1 parsing**
- `test_basic_fixture_parses` (oru_basic.hl7): 2 OBX → 2 Observations.
- `test_terminators_lf`, `_crlf`, `_cr`, `_mixed`.
- `test_trailing_newline_ignored`.
- `test_custom_encoding_chars_from_msh2` (field/component/repetition/escape/subcomponent + custom field separator).
- `test_wrong_message_type_rejected`, `test_wrong_version_rejected`, `test_missing_msh_rejected`.
- `test_unknown_segment_rejected`, `test_duplicate_pid_rejected`, `test_duplicate_obr_rejected` (per Q8).

**AC2 escapes**
- `test_unescape_F_S_T_R_E` → `| ^ & ~ \`.
- `test_escape_not_treated_as_separator` (escaped `|` stays data).
- `test_truncated_escape_rejected`, `test_unknown_escape_rejected` (per Q10).

**AC3 Bundle shape**
- `test_bundle_type_transaction`, `test_counts_1_1_N`.
- `test_diagnostic_report_result_references_each_observation`.
- `test_subject_references_patient`.
- `test_entry_request_and_fullurl` (per Q2).

**AC4 value types**
- `test_nm_value_quantity` (value, unit, UCUM system, code).
- `test_st_value_string`.
- `test_obx2_other_type_rejected` (TX, SN, CE, CWE, DT, TS, empty).
- `test_nm_non_numeric_rejected`, `test_nm_empty_value_rejected` (per Q6).

**AC5 interpretation**
- `test_interpretation_N_H_L_HH_LL` (5 cases).
- `test_interpretation_system_v3`.
- `test_interpretation_unknown_rejected`.
- `test_interpretation_empty_omitted` (per Q5).

**AC6 status**
- `test_status_F_P_C`.
- `test_status_unknown_rejected`, `test_status_empty_rejected`.

**AC7 reference range**
- `test_range_numeric_lo_hi` (low/high valueQuantity, unit from OBX-6).
- `test_range_negative_and_spaces`.
- `test_range_non_numeric_keeps_text_omits_lowhigh`.
- `test_range_empty_keeps_text`.
- `test_range_low_gt_high_rejected` (per decision).

**AC8 missing unit**
- `test_nm_missing_unit_rejected`.
- `test_nm_empty_unit_rejected`.

**AC9 typed errors / no partial bundle**
- `test_malformed_truncated_segment_rejected`.
- `test_missing_required_field_rejected`.
- `test_no_observations_rejected` (per Q7).
- `test_partial_message_no_bundle_emitted` (assert exception, no return).
- `test_conversion_error_is_typed` (isinstance ConversionError; has `.code`, `.message`).
- `test_phi_not_in_error_message` (synthetic PHI-ish tokens absent).

**AC10 logging**
- `test_logging_emits_control_id_and_code_only` (caplog; assert no name/DOB/MRN).
- `test_logging_no_patient_data_on_success` (optional).

**Edge / safety**
- `test_no_io_in_converter` (monkeypatch open? or inspect) — INFER, optional.
- `test_deterministic_output`.
- `test_custom_encoding_chars` (AC1).
- `test_diagnostic_report_status_per_decision` (per Q1).
- `test_patient_fields_from_pid` (per Q11).
- `test_diagnostic_report_fields_from_obr` (per Q12).
- `test_timestamp_normalization` (per Q14).
- `test_repetition_rejected` (per Q9).
- `test_unknown_segment_rejected` (per Q8).

## 7. Non-goals (explicit)
- No MLLP, persistence, ADT/ORM, FHIR server posting (task).
- No external LOINC/UCUM validation (no tables shipped) — only system/requiredness checks.
- No multi-message batch parsing; one message per `convert` call.
- No `dataAbsentReason`, `Observation.category`, `issued`, billing, or extended demographics beyond PID-3/5/7/8.
- No retry, caching, or I/O in converter.
- No changes to scaffold files (`AGENTS.md`, `pyproject.toml`, agent definitions, `opencode.json`).

## 8. Risks for the human to check
Resolved by human confirmation (see §2): DiagnosticReport.status (Q1), transaction reference shape (Q2), strict rejection of NTE/Zxx/componented OBX-6/repeated OBX-8/PID-3/timezone-fractional timestamps (Q8/Q9/Q14), and the placeholder patient identifier system (Q11).
- **Q3/Q4 (no LOINC/UCUM table)** means we cannot catch a wrong code/unit beyond non-empty/system; clinical validation must happen upstream or later.
- **Python 3.14 vs stated 3.11** (environment, not code): code targets 3.11 features only.
- **Windows CRLF** in fixtures: parser honors `\r` per AC1; tests cover all three terminators.
- **PHI discipline**: error messages and logs were reviewed in REVIEW phase for accidental name/DOB/MRN.
- **Patient identity at go-live**: `urn:id:NORTHVALE` is a synthetic placeholder; swap in the real URI/OID before production.

## 9. Gate
**Human approved.** IMPLEMENT, REVIEW, and HANDOFF were completed on branch `fde/001-oru-to-fhir`; the four §2 items were confirmed by the human and are recorded in `handoff/handoff-001.md`.
EOF