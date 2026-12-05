# 001: Convert ORU^R01 to FHIR R4 Bundle

Implement `convert(message: str) -> dict` in src/bridge/converter.py (plus parser module as needed).

## Acceptance criteria
1. Parses MSH/PID/OBR/OBX; handles \r, \r\n, \n terminators; honors encoding chars from MSH-2.
2. Unescapes \F\ \S\ \T\ \R\ \E\ in text fields.
3. Output is a FHIR R4 `transaction` Bundle: 1 Patient, 1 DiagnosticReport, N Observations; DiagnosticReport.result references each Observation.
4. OBX-2 NM -> valueQuantity (value, unit, UCUM system). ST -> valueString. Other types -> reject.
5. OBX-8 flags N/H/L/HH/LL -> Observation.interpretation (v3-ObservationInterpretation). Unknown flag -> reject.
6. OBX-11 F->final, P->preliminary, C->corrected. Unknown -> reject.
7. OBX-7 reference range -> referenceRange low/high when numeric "lo-hi"; otherwise omit and keep text.
8. Missing unit on an NM value -> reject (never default).
9. Malformed or partial message -> raise typed `ConversionError(code, message)`. No partial Bundles, ever.
10. Logging: MSH-10 and error code only.

## Out of scope
MLLP networking, persistence, ADT/ORM messages, FHIR server posting.
