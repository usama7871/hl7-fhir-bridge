"""HL7 v2.5.1 ORU^R01 -> FHIR R4 transaction Bundle converter.

Pure function core: no I/O.
"""

from __future__ import annotations

import logging
from decimal import Decimal, InvalidOperation

from .errors import ConversionError
from .parser import ParsedMessage, parse_message

logger = logging.getLogger("bridge.converter")

UCUM_SYSTEM = "http://unitsofmeasure.org"
INTERP_SYSTEM = "http://terminology.hl7.org/CodeSystem/v3-ObservationInterpretation"

STATUS_MAP = {
    "F": "final",
    "P": "preliminary",
    "C": "corrected",
}

INTERP_ALLOWED = {"N", "H", "L", "HH", "LL"}


def convert(message: str) -> dict:
    """Convert an ORU^R01 HL7 message to a FHIR R4 transaction Bundle."""
    control_id = None
    try:
        parsed = parse_message(message)
        control_id = parsed.control_id
        bundle = _build_bundle(parsed)
        return bundle
    except ConversionError as exc:
        logger.error(
            "conversion_failed control_id=%s code=%s",
            control_id if control_id is not None else "unknown",
            exc.code,
        )
        raise
    except Exception:  # noqa: BLE001 - safety boundary: never emit partial bundle
        logger.error(
            "conversion_failed control_id=%s code=%s",
            control_id if control_id is not None else "unknown",
            "INTERNAL_ERROR",
        )
        raise ConversionError("INTERNAL_ERROR", "Message could not be converted") from None


def _build_bundle(parsed: ParsedMessage) -> dict:
    patient = _build_patient(parsed)
    observations = [_build_observation(obx, i, patient["id"]) for i, obx in enumerate(parsed.obx, start=1)]
    report = _build_diagnostic_report(parsed, patient["id"], observations)

    entries = [
        _entry(patient, "Patient"),
        _entry(report, "DiagnosticReport"),
        *[_entry(obs, "Observation") for obs in observations],
    ]
    return {
        "resourceType": "Bundle",
        "type": "transaction",
        "entry": entries,
    }


def _ref(resource_type: str, rid: str) -> str:
    # Resources created in this transaction must be referenced by fullUrl,
    # not by a server-assigned id that does not exist yet.
    return f"urn:uuid:{_stable_uuid(resource_type, rid)}"


def _entry(resource: dict, resource_type: str) -> dict:
    rid = resource["id"]
    return {
        "fullUrl": _ref(resource_type, rid),
        "resource": resource,
        "request": {"method": "POST", "url": resource_type},
    }


def _stable_uuid(resource_type: str, rid: str) -> str:
    # Deterministic, non-random UUID-shaped string for stable tests and traceability.
    # Not security-sensitive; derived only from resource type and logical id.
    seed = f"{resource_type}/{rid}".encode().hex()
    h = (seed + "0" * 32)[:32]
    return f"{h[0:8]}-{h[8:12]}-4{h[13:16]}-8{h[17:20]}-{h[20:32]}"


def _build_patient(parsed: ParsedMessage) -> dict:
    pid = parsed.pid
    resource: dict = {
        "resourceType": "Patient",
        "id": "1",
    }

    ident = pid["identifier"]
    identifier: dict = {"value": ident["value"]}
    if ident.get("type"):
        identifier["type"] = {"text": ident["type"]}
    if ident.get("assigning_authority"):
        identifier["system"] = f"urn:id:{ident['assigning_authority']}"
    resource["identifier"] = [identifier]

    name = pid.get("name", {})
    family = name.get("family")
    given = name.get("given")
    if family or given:
        name_obj: dict = {}
        if family:
            name_obj["family"] = family
        if given:
            name_obj["given"] = [given]
        resource["name"] = [name_obj]

    birth_date = pid.get("birth_date")
    if birth_date:
        resource["birthDate"] = _normalize_date(birth_date, "PID-7")

    sex = (pid.get("sex") or "").upper()
    sex_map = {"M": "male", "F": "female", "O": "other", "U": "unknown"}
    if sex:
        if sex not in sex_map:
            raise ConversionError("INVALID_SEX", "Unsupported PID-8 administrative sex")
        resource["gender"] = sex_map[sex]

    return resource


def _build_diagnostic_report(
    parsed: ParsedMessage, patient_id: str, observations: list[dict]
) -> dict:
    obr = parsed.obr
    code = obr["code"]
    _require_loinc(code, "OBR-4")

    status = _diagnostic_report_status(parsed.obx)

    resource: dict = {
        "resourceType": "DiagnosticReport",
        "id": "1",
        "status": status,
        "code": {
            "coding": [
                {
                    "system": "http://loinc.org",
                    "code": code["code"],
                    "display": code.get("display") or code["code"],
                }
            ],
            "text": code.get("display") or code["code"],
        },
        "subject": {"reference": _ref("Patient", patient_id)},
        "result": [{"reference": _ref("Observation", obs["id"])} for obs in observations],
    }

    identifiers = []
    if obr.get("placer_order"):
        identifiers.append({"system": "urn:id:placer-order", "value": obr["placer_order"]})
    if obr.get("filler_order"):
        identifiers.append({"system": "urn:id:filler-order", "value": obr["filler_order"]})
    if identifiers:
        resource["identifier"] = identifiers

    obs_dt = obr.get("observation_datetime")
    if obs_dt:
        resource["effectiveDateTime"] = _normalize_datetime(obs_dt, "OBR-7")

    return resource


def _diagnostic_report_status(obx_list: list[dict]) -> str:
    # Option A Q1: final if all F; preliminary if any P; corrected if any C.
    # Most-severe-wins ordering F < P < C for mixed.
    statuses = {obx.get("status") for obx in obx_list}
    if "C" in statuses:
        return "corrected"
    if "P" in statuses:
        return "preliminary"
    if statuses == {"F"}:
        return "final"
    # Should not happen because OBX status already validated; be defensive.
    raise ConversionError("INVALID_STATUS", "Unable to derive DiagnosticReport.status")


def _build_observation(obx: dict, index: int, patient_id: str) -> dict:
    code = obx["code"]
    _require_loinc(code, f"OBX-{index}-3")

    status = _map_observation_status(obx.get("status", ""), f"OBX-{index}-11")
    value_type = obx.get("value_type", "")

    resource: dict = {
        "resourceType": "Observation",
        "id": str(index),
        "status": status,
        "code": {
            "coding": [
                {
                    "system": "http://loinc.org",
                    "code": code["code"],
                    "display": code.get("display") or code["code"],
                }
            ],
            "text": code.get("display") or code["code"],
        },
        "subject": {"reference": _ref("Patient", patient_id)},
    }

    if value_type == "NM":
        resource["valueQuantity"] = _build_quantity(obx, index)
    elif value_type == "ST":
        value = obx.get("value", "")
        if value == "":
            raise ConversionError("EMPTY_VALUE", f"Missing OBX-5 value for OBX {index}")
        resource["valueString"] = value
    else:
        raise ConversionError("UNSUPPORTED_OBX2", f"Unsupported OBX-2 value type for OBX {index}")

    interp = obx.get("interpretation", "")
    if interp:
        if interp not in INTERP_ALLOWED:
            raise ConversionError("INVALID_INTERPRETATION", f"Unsupported OBX-8 flag for OBX {index}")
        resource["interpretation"] = [
            {
                "coding": [
                    {
                        "system": INTERP_SYSTEM,
                        "code": interp,
                    }
                ]
            }
        ]

    ref_range = obx.get("reference_range", "")
    if ref_range:
        rr = _build_reference_range(ref_range, obx.get("units", ""), index, value_type)
        if rr is not None:
            resource["referenceRange"] = [rr]

    return resource


def _build_quantity(obx: dict, index: int) -> dict:
    raw_value = obx.get("value", "")
    if raw_value == "":
        raise ConversionError("EMPTY_VALUE", f"Missing OBX-5 value for OBX {index}")
    unit = obx.get("units", "")
    if not unit:
        raise ConversionError("MISSING_UNIT", f"Missing OBX-6 unit for NM OBX {index}")
    value = _parse_decimal(raw_value)
    if value is None:
        raise ConversionError("INVALID_NUMBER", f"Non-numeric OBX-5 value for OBX {index}")
    return {
        "value": _decimal_to_number(value),
        "unit": unit,
        "system": UCUM_SYSTEM,
        "code": unit,
    }


def _decimal_to_number(value: Decimal) -> int | float:
    if value == value.to_integral():
        # Keep as int when it is an integer value? 13.5 should be float; 13.0 -> int is fine.
        # But avoid changing semantics; 13.0 can be int.
        integral = int(value.to_integral())
        if Decimal(integral) == value:
            return integral
    return float(value)


def _build_reference_range(
    raw: str, unit: str, index: int, value_type: str
) -> dict | None:
    text = raw.strip()
    if not text:
        return None
    # Numeric lo-hi
    if "-" in text:
        # Split on hyphen - but be careful with negative numbers.
        # Strategy: find a hyphen that separates two numeric parts.
        parts = _split_numeric_range(text)
        if parts is not None:
            low_s, high_s = parts
            low = _parse_decimal(low_s)
            high = _parse_decimal(high_s)
            if low is None or high is None:
                return {"text": raw}
            if low > high:
                raise ConversionError("INVALID_RANGE", f"Reference range low > high for OBX {index}")
            rr: dict = {
                "low": _range_quantity(low, unit, value_type),
                "high": _range_quantity(high, unit, value_type),
            }
            return rr
    return {"text": raw}


def _split_numeric_range(text: str) -> tuple[str, str] | None:
    # Attempt to parse numeric "lo-hi" allowing optional whitespace and leading minus.
    # We try all hyphen positions where both sides look numeric.
    compact = text.strip()
    for i in range(1, len(compact)):
        if compact[i] != "-":
            continue
        left = compact[:i].strip()
        right = compact[i + 1 :].strip()
        if not left or not right:
            continue
        if _looks_numeric(left) and _looks_numeric(right):
            return left, right
    return None


def _parse_decimal(raw: str) -> Decimal | None:
    try:
        value = Decimal(raw)
    except (InvalidOperation, ValueError):
        return None
    if not value.is_finite():
        return None
    return value


def _looks_numeric(s: str) -> bool:
    return _parse_decimal(s) is not None


def _range_quantity(value: Decimal, unit: str, value_type: str) -> dict:
    q: dict = {"value": _decimal_to_number(value)}
    if unit and value_type == "NM":
        q["unit"] = unit
        q["system"] = UCUM_SYSTEM
        q["code"] = unit
    return q


def _map_observation_status(status: str, field_name: str) -> str:
    if not status:
        raise ConversionError("MISSING_STATUS", f"Missing OBX-11 status in {field_name}")
    mapped = STATUS_MAP.get(status)
    if mapped is None:
        raise ConversionError("INVALID_STATUS", f"Unsupported OBX-11 status in {field_name}")
    return mapped


def _require_loinc(code: dict, field_name: str) -> None:
    if code.get("system") != "LN":
        raise ConversionError("UNSUPPORTED_CODING_SYSTEM", f"Unsupported coding system in {field_name}")
    if not code.get("code"):
        raise ConversionError("MISSING_CODE", f"Missing code in {field_name}")


def _normalize_date(value: str, field_name: str) -> str:
    # HL7 date: YYYYMMDD
    v = value.strip()
    if len(v) == 8 and v.isdigit():
        yyyy, mm, dd = v[0:4], v[4:6], v[6:8]
        _validate_date_parts(yyyy, mm, dd, field_name)
        return f"{yyyy}-{mm}-{dd}"
    # also accept YYYYMMDDHHMMSS... take date part
    if len(v) >= 8 and v[:8].isdigit():
        yyyy, mm, dd = v[0:4], v[4:6], v[6:8]
        _validate_date_parts(yyyy, mm, dd, field_name)
        return f"{yyyy}-{mm}-{dd}"
    raise ConversionError("INVALID_DATE", f"Invalid date in {field_name}")


def _normalize_datetime(value: str, field_name: str) -> str:
    v = value.strip()
    # Accept YYYYMMDDHHMMSS or YYYYMMDDHHMM
    if len(v) == 14 and v.isdigit():
        yyyy, mm, dd = v[0:4], v[4:6], v[6:8]
        hh, mi, ss = v[8:10], v[10:12], v[12:14]
        _validate_date_parts(yyyy, mm, dd, field_name)
        _validate_time_parts(hh, mi, ss, field_name)
        return f"{yyyy}-{mm}-{dd}T{hh}:{mi}:{ss}"
    if len(v) == 12 and v.isdigit():
        yyyy, mm, dd = v[0:4], v[4:6], v[6:8]
        hh, mi = v[8:10], v[10:12]
        _validate_date_parts(yyyy, mm, dd, field_name)
        _validate_time_parts(hh, mi, "00", field_name)
        return f"{yyyy}-{mm}-{dd}T{hh}:{mi}:00"
    if len(v) == 8 and v.isdigit():
        yyyy, mm, dd = v[0:4], v[4:6], v[6:8]
        _validate_date_parts(yyyy, mm, dd, field_name)
        return f"{yyyy}-{mm}-{dd}"
    raise ConversionError("INVALID_DATETIME", f"Invalid datetime in {field_name}")


def _validate_date_parts(yyyy: str, mm: str, dd: str, field_name: str) -> None:
    y, m, d = int(yyyy), int(mm), int(dd)
    if y < 1 or m < 1 or m > 12 or d < 1 or d > 31:
        raise ConversionError("INVALID_DATE", f"Invalid date in {field_name}")


def _validate_time_parts(hh: str, mi: str, ss: str, field_name: str) -> None:
    h, m, s = int(hh), int(mi), int(ss)
    if h > 23 or m > 59 or s > 59:
        raise ConversionError("INVALID_DATETIME", f"Invalid datetime in {field_name}")
