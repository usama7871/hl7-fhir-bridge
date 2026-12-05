# Continuation prompt — task 001 (paste to resume)

You are continuing FDE task 001 in repo `D:\agent\hl7-fhir-bridge` on branch `fde/001-oru-to-fhir`. Read `AGENTS.md`, `TASKS/001-oru-to-fhir.md`, and `handoff/plan-001.md` first; they are the source of truth.

Goal: finish IMPLEMENT → REVIEW → HANDOFF for task 001. Do not start a new task.

Hard rules (from AGENTS.md): work only on branch `fde/001-oru-to-fhir`, never commit to `main`, never push. Never run rm -rf / git reset --hard / git clean / force-push / anything outside this repo. Never install deps not in pyproject.toml. Never invent clinical mappings; if a code/unit/status is not in the spec, reject with a typed `ConversionError`. Synthetic data only. Logs may contain MSH-10 + error code only — never patient name/DOB/MRN. Do not claim done until `pytest -q` and `ruff check .` pass; paste actual output in the handoff. If unsure/blocked after two attempts, stop and write the blocker in the handoff.

Decisions: `handoff/plan-001.md` §2 lists open questions with Option A defaults. If the human has not answered, use Option A defaults and flag each one in `handoff/handoff-001.md` "Decisions made and why".

Phases:
1. IMPLEMENT — use @implementer. Confirm branch is `fde/001-oru-to-fhir`, not main. Write failing tests first in `tests/test_converter.py` (and `tests/test_parser.py` if split) per plan §6, then minimum code in `src/bridge/errors.py`, `parser.py`, `converter.py` (and `logging.py`/`__init__.py`), stdlib + pytest + ruff only. Run `pytest -q` and `ruff check .` after each change. Commit small with messages referencing task id `001`. No scope creep; record out-of-scope ideas in handoff.
2. REVIEW — use @reviewer on `git diff main` (read-only git/pytest). Fix all BLOCKING findings, then re-review until no blocking findings. Output BLOCKING/NON-BLOCKING with file:line.
3. HANDOFF — write `handoff/handoff-001.md` using `handoff/TEMPLATE.md`, with Status, What changed (files), Decisions made and why, Test + lint output (pasted, not summarized), Known gaps / out-of-scope ideas, Risks for the human to check. Include the actual `pytest -q` and `ruff check .` output. Do not claim done unless both pass.

Stop conditions: if blocked after two attempts on any item, write the blocker in the handoff and stop. Do not thrash. Never claim done without passing tests + lint pasted in the handoff.

Deliverable when finished: branch `fde/001-oru-to-fhir` with commits, passing `pytest -q` and `ruff check .`, and `handoff/handoff-001.md` complete. Do not push.
EOF