import logging
from pathlib import Path

import pytest

from bridge.converter import convert
from bridge.errors import ConversionError

FIXTURE_DIR = Path(__file__).parent / "fixtures"


def load_fixture(name: str) -> str:
    # Preserve the fixture bytes as text; tests manipulate terminators explicitly.
    return (FIXTURE_DIR / name).read_text(encoding="utf-8")


def base_message() -> str:
    return load_fixture("oru_basic.hl7")


def get_resources(bundle: dict, resource_type: str) -> list[dict]:
    return [
        e["resource"]
        for e in bundle.get("entry", [])
        if e.get("resource", {}).get("resourceType") == resource_type
    ]


def get_observations(bundle: dict) -> list[dict]:
    return get_resources(bundle, "Observation")


def get_patient(bundle: dict) -> dict:
    patients = get_resources(bundle, "Patient")
    assert len(patients) == 1
    return patients[0]


def get_diagnostic_report(bundle: dict) -> dict:
    reports = get_resources(bundle, "DiagnosticReport")
    assert len(reports) == 1
    return reports[0]


# --- AC1: Parses MSH/PID/OBR/OBX; terminators; honors MSH-2 encoding chars ---


def test_basic_fixture_parses():
    bundle = convert(base_message())
    assert bundle["resourceType"] == "Bundle"
    assert len(get_observations(bundle)) == 2


@pytest.mark.parametrize(
    "terminator",
    ["\n", "\r\n", "\r"],
)
def test_terminators(terminator):
    msg = base_message().replace("\n", terminator)
    bundle = convert(msg)
    assert len(get_observations(bundle)) == 2


def test_mixed_terminators():
    lines = base_message().splitlines()
    msg = lines[0] + "\r\n" + lines[1] + "\r" + lines[2] + "\n" + "\n".join(lines[3:])
    bundle = convert(msg)
    assert len(get_observations(bundle)) == 2


def test_trailing_newline_ignored():
    bundle = convert(base_message() + "\n\n")
    assert len(get_observations(bundle)) == 2


def test_custom_encoding_chars_from_msh2():
    # Custom MSH-2: component *, repetition %, escape #, subcomponent @
    # Field separator is still | here.
    msg = (
        "MSH|*%#@|LIS|NORTHVALE|EMR|NORTHVALE|20260115083000||ORU*R01|MSG0001|P|2.5.1\n"
        "PID|1||SYN000123***NORTHVALE*MR||DOE*JANE***||19800101|F\n"
        "OBR|1|ORD001|FIL001|718-7*Hemoglobin*LN|||20260115080000\n"
        "OBX|1|NM|718-7*Hemoglobin*LN||13.5|g/dL|12.0-16.0|N|||F\n"
    )
    bundle = convert(msg)
    obs = get_observations(bundle)
    assert len(obs) == 1
    assert obs[0]["code"]["coding"][0]["code"] == "718-7"


def test_wrong_message_type_rejected():
    msg = base_message().replace("ORU^R01", "ADT^A01", 1)
    with pytest.raises(ConversionError) as exc:
        convert(msg)
    assert exc.value.code


def test_wrong_version_rejected():
    msg = base_message().replace("|2.5.1", "|2.3", 1)
    with pytest.raises(ConversionError) as exc:
        convert(msg)
    assert exc.value.code


def test_missing_msh_rejected():
    msg = "\n".join(base_message().splitlines()[1:])
    with pytest.raises(ConversionError) as exc:
        convert(msg)
    assert exc.value.code


def test_unknown_segment_rejected():
    msg = base_message() + "\nNTE|1||note"
    with pytest.raises(ConversionError) as exc:
        convert(msg)
    assert exc.value.code


def test_duplicate_pid_rejected():
    lines = base_message().splitlines()
    pid = lines[1]
    msg = "\n".join(lines[:2] + [pid] + lines[2:])
    with pytest.raises(ConversionError) as exc:
        convert(msg)
    assert exc.value.code


def test_duplicate_obr_rejected():
    lines = base_message().splitlines()
    obr = lines[2]
    msg = "\n".join(lines[:3] + [obr] + lines[3:])
    with pytest.raises(ConversionError) as exc:
        convert(msg)
    assert exc.value.code


# --- AC2: Unescapes \F\ \S\ \T\ \R\ \E\ in text fields ---


def test_unescape_F_S_T_R_E():
    # OBX-3 text contains escaped chars; they must be unescaped in the display.
    msg = (
        "MSH|^~\\&|LIS|NORTHVALE|EMR|NORTHVALE|20260115083000||ORU^R01|MSG0001|P|2.5.1\n"
        "PID|1||SYN000123^^^NORTHVALE^MR||DOE^JANE^^^||19800101|F\n"
        "OBR|1|ORD001|FIL001|718-7^Hemoglobin^LN|||20260115080000\n"
        "OBX|1|ST|NOTE^Esc\\F\\\\S\\\\T\\\\R\\\\E\\^LN||ok||||||F\n"
    )
    bundle = convert(msg)
    obs = get_observations(bundle)[0]
    # The coding display/text should contain the unescaped chars.
    display = obs["code"]["coding"][0].get("display", "") + obs["code"].get("text", "")
    for ch in ["|", "^", "&", "~", "\\"]:
        assert ch in display


def test_escape_not_treated_as_separator():
    # \F\ should become | data, not a field separator.
    msg = (
        "MSH|^~\\&|LIS|NORTHVALE|EMR|NORTHVALE|20260115083000||ORU^R01|MSG0001|P|2.5.1\n"
        "PID|1||SYN000123^^^NORTHVALE^MR||DOE^JANE^^^||19800101|F\n"
        "OBR|1|ORD001|FIL001|718-7^Hemoglobin^LN|||20260115080000\n"
        "OBX|1|ST|NOTE^Text^LN||value\\F\\more||||||F\n"
    )
    bundle = convert(msg)
    obs = get_observations(bundle)[0]
    assert obs["valueString"] == "value|more"


def test_truncated_escape_rejected():
    msg = base_message().replace("Hemoglobin", "Hemo\\F", 1)
    # This creates a truncated escape if we cut it - instead build explicitly.
    msg = (
        "MSH|^~\\&|LIS|NORTHVALE|EMR|NORTHVALE|20260115083000||ORU^R01|MSG0001|P|2.5.1\n"
        "PID|1||SYN000123^^^NORTHVALE^MR||DOE^JANE^^^||19800101|F\n"
        "OBR|1|ORD001|FIL001|718-7^Hemoglobin^LN|||20260115080000\n"
        "OBX|1|ST|NOTE^Text^LN||bad\\F||||||F\n"
    )
    with pytest.raises(ConversionError) as exc:
        convert(msg)
    assert exc.value.code


def test_unknown_escape_rejected():
    msg = (
        "MSH|^~\\&|LIS|NORTHVALE|EMR|NORTHVALE|20260115083000||ORU^R01|MSG0001|P|2.5.1\n"
        "PID|1||SYN000123^^^NORTHVALE^MR||DOE^JANE^^^||19800101|F\n"
        "OBR|1|ORD001|FIL001|718-7^Hemoglobin^LN|||20260115080000\n"
        "OBX|1|ST|NOTE^Text^LN||bad\\Z\\||||||F\n"
    )
    with pytest.raises(ConversionError) as exc:
        convert(msg)
    assert exc.value.code


# --- AC3: Bundle shape, references ---


def test_bundle_type_transaction():
    bundle = convert(base_message())
    assert bundle["resourceType"] == "Bundle"
    assert bundle["type"] == "transaction"


def test_counts_1_1_n():
    bundle = convert(base_message())
    assert len(get_resources(bundle, "Patient")) == 1
    assert len(get_resources(bundle, "DiagnosticReport")) == 1
    assert len(get_observations(bundle)) == 2


def test_diagnostic_report_result_references_each_observation():
    bundle = convert(base_message())
    report = get_diagnostic_report(bundle)
    obs = get_observations(bundle)
    refs = [r["reference"] for r in report.get("result", [])]
    assert len(refs) == len(obs)
    for o in obs:
        # reference should resolve to this observation (by id or fullUrl)
        oid = o.get("id")
        full_urls = [
            e.get("fullUrl")
            for e in bundle["entry"]
            if e.get("resource") is o
        ]
        assert any(r == f"Observation/{oid}" or r in full_urls for r in refs)


def test_subject_references_patient():
    bundle = convert(base_message())
    patient = get_patient(bundle)
    pid = patient.get("id")
    patient_full_urls = [
        e.get("fullUrl") for e in bundle["entry"] if e.get("resource") is patient
    ]
    report = get_diagnostic_report(bundle)
    report_subject = report.get("subject", {}).get("reference")
    assert report_subject == f"Patient/{pid}" or report_subject in patient_full_urls
    for obs in get_observations(bundle):
        subj = obs.get("subject", {}).get("reference")
        assert subj == f"Patient/{pid}" or subj in patient_full_urls


def test_entry_request_and_fullurl():
    bundle = convert(base_message())
    for entry in bundle.get("entry", []):
        assert "fullUrl" in entry
        req = entry.get("request", {})
        assert req.get("method") == "POST"
        assert req.get("url") == entry["resource"]["resourceType"]


# --- AC4: OBX-2 NM -> valueQuantity, ST -> valueString, others reject ---


def test_nm_value_quantity():
    bundle = convert(base_message())
    obs = get_observations(bundle)[0]
    q = obs["valueQuantity"]
    assert q["value"] == 13.5
    assert q["unit"] == "g/dL"
    assert q["system"] == "http://unitsofmeasure.org"
    assert q["code"] == "g/dL"


def test_st_value_string():
    msg = (
        "MSH|^~\\&|LIS|NORTHVALE|EMR|NORTHVALE|20260115083000||ORU^R01|MSG0001|P|2.5.1\n"
        "PID|1||SYN000123^^^NORTHVALE^MR||DOE^JANE^^^||19800101|F\n"
        "OBR|1|ORD001|FIL001|718-7^Hemoglobin^LN|||20260115080000\n"
        "OBX|1|ST|NOTE^Note^LN||positive||||||F\n"
    )
    bundle = convert(msg)
    obs = get_observations(bundle)[0]
    assert obs["valueString"] == "positive"
    assert "valueQuantity" not in obs


@pytest.mark.parametrize("obx2", ["TX", "SN", "CE", "CWE", "DT", "TS", ""])
def test_obx2_other_type_rejected(obx2):
    lines = base_message().splitlines()
    # Replace OBX-2 in first OBX (field index 2)
    parts = lines[3].split("|")
    parts[2] = obx2
    lines[3] = "|".join(parts)
    with pytest.raises(ConversionError) as exc:
        convert("\n".join(lines))
    assert exc.value.code


def test_nm_non_numeric_rejected():
    lines = base_message().splitlines()
    parts = lines[3].split("|")
    parts[5] = "abc"
    lines[3] = "|".join(parts)
    with pytest.raises(ConversionError) as exc:
        convert("\n".join(lines))
    assert exc.value.code


def test_nm_empty_value_rejected():
    lines = base_message().splitlines()
    parts = lines[3].split("|")
    parts[5] = ""
    lines[3] = "|".join(parts)
    with pytest.raises(ConversionError) as exc:
        convert("\n".join(lines))
    assert exc.value.code


# --- AC5: OBX-8 interpretation ---


@pytest.mark.parametrize(
    "flag,expected",
    [
        ("N", "N"),
        ("H", "H"),
        ("L", "L"),
        ("HH", "HH"),
        ("LL", "LL"),
    ],
)
def test_interpretation_flags(flag, expected):
    lines = base_message().splitlines()
    parts = lines[3].split("|")
    parts[8] = flag
    lines[3] = "|".join(parts)
    bundle = convert("\n".join(lines))
    obs = get_observations(bundle)[0]
    interp = obs["interpretation"][0]["coding"][0]
    assert interp["code"] == expected
    assert (
        interp["system"]
        == "http://terminology.hl7.org/CodeSystem/v3-ObservationInterpretation"
    )


def test_interpretation_unknown_rejected():
    lines = base_message().splitlines()
    parts = lines[3].split("|")
    parts[8] = "A"
    lines[3] = "|".join(parts)
    with pytest.raises(ConversionError) as exc:
        convert("\n".join(lines))
    assert exc.value.code


def test_interpretation_empty_omitted():
    lines = base_message().splitlines()
    parts = lines[3].split("|")
    parts[8] = ""
    lines[3] = "|".join(parts)
    bundle = convert("\n".join(lines))
    obs = get_observations(bundle)[0]
    assert "interpretation" not in obs


# --- AC6: OBX-11 status ---


@pytest.mark.parametrize(
    "obx11,expected",
    [("F", "final"), ("P", "preliminary"), ("C", "corrected")],
)
def test_status_mapping(obx11, expected):
    lines = base_message().splitlines()
    parts = lines[3].split("|")
    parts[11] = obx11
    lines[3] = "|".join(parts)
    bundle = convert("\n".join(lines))
    obs = get_observations(bundle)[0]
    assert obs["status"] == expected


def test_status_unknown_rejected():
    lines = base_message().splitlines()
    parts = lines[3].split("|")
    parts[11] = "X"
    lines[3] = "|".join(parts)
    with pytest.raises(ConversionError) as exc:
        convert("\n".join(lines))
    assert exc.value.code


def test_status_empty_rejected():
    lines = base_message().splitlines()
    parts = lines[3].split("|")
    parts[11] = ""
    lines[3] = "|".join(parts)
    with pytest.raises(ConversionError) as exc:
        convert("\n".join(lines))
    assert exc.value.code


# --- AC7: OBX-7 reference range ---


def test_range_numeric_lo_hi():
    bundle = convert(base_message())
    obs = get_observations(bundle)[0]
    rr = obs["referenceRange"][0]
    assert rr["low"]["value"] == 12.0
    assert rr["high"]["value"] == 16.0
    assert rr["low"]["unit"] == "g/dL"
    assert rr["high"]["system"] == "http://unitsofmeasure.org"


def test_range_negative_and_spaces():
    msg = (
        "MSH|^~\\&|LIS|NORTHVALE|EMR|NORTHVALE|20260115083000||ORU^R01|MSG0001|P|2.5.1\n"
        "PID|1||SYN000123^^^NORTHVALE^MR||DOE^JANE^^^||19800101|F\n"
        "OBR|1|ORD001|FIL001|718-7^Hemoglobin^LN|||20260115080000\n"
        "OBX|1|NM|718-7^Hemoglobin^LN||13.5|g/dL| -5.0 - 10.5 |N|||F\n"
    )
    bundle = convert(msg)
    rr = get_observations(bundle)[0]["referenceRange"][0]
    assert rr["low"]["value"] == -5.0
    assert rr["high"]["value"] == 10.5


def test_range_non_numeric_keeps_text_omits_lowhigh():
    lines = base_message().splitlines()
    parts = lines[3].split("|")
    parts[7] = "negative"
    lines[3] = "|".join(parts)
    bundle = convert("\n".join(lines))
    rr = get_observations(bundle)[0]["referenceRange"][0]
    assert "low" not in rr
    assert "high" not in rr
    assert rr["text"] == "negative"


def test_range_empty_omits_reference_range_or_text():
    lines = base_message().splitlines()
    parts = lines[3].split("|")
    parts[7] = ""
    lines[3] = "|".join(parts)
    bundle = convert("\n".join(lines))
    obs = get_observations(bundle)[0]
    # No numeric range, no text - omit referenceRange entirely
    assert "referenceRange" not in obs or obs["referenceRange"] == [] or all(
        "low" not in r and "high" not in r and not r.get("text") for r in obs.get("referenceRange", [])
    )


# --- AC8: Missing unit on NM -> reject ---


def test_nm_missing_unit_rejected():
    lines = base_message().splitlines()
    parts = lines[3].split("|")
    parts[6] = ""
    lines[3] = "|".join(parts)
    with pytest.raises(ConversionError) as exc:
        convert("\n".join(lines))
    assert exc.value.code


# --- AC9: typed errors, no partial bundles ---


def test_malformed_message_rejected():
    with pytest.raises(ConversionError) as exc:
        convert("garbage")
    assert exc.value.code
    assert isinstance(exc.value.message, str)


def test_missing_pid_rejected():
    lines = [l for l in base_message().splitlines() if not l.startswith("PID|")]
    with pytest.raises(ConversionError):
        convert("\n".join(lines))


def test_missing_obr_rejected():
    lines = [l for l in base_message().splitlines() if not l.startswith("OBR|")]
    with pytest.raises(ConversionError):
        convert("\n".join(lines))


def test_no_observations_rejected():
    lines = [l for l in base_message().splitlines() if not l.startswith("OBX|")]
    with pytest.raises(ConversionError) as exc:
        convert("\n".join(lines))
    assert exc.value.code


def test_partial_message_no_bundle_emitted():
    # Ensure convert never returns a partial bundle on error.
    lines = base_message().splitlines()
    parts = lines[4].split("|")
    parts[11] = "X"  # bad status in second OBX
    lines[4] = "|".join(parts)
    result = None
    with pytest.raises(ConversionError):
        result = convert("\n".join(lines))
    assert result is None


def test_conversion_error_is_typed():
    with pytest.raises(ConversionError) as exc:
        convert("")
    err = exc.value
    assert isinstance(err, ConversionError)
    assert hasattr(err, "code")
    assert hasattr(err, "message")
    assert isinstance(err.code, str)
    assert isinstance(err.message, str)


def test_phi_not_in_error_message():
    # Inject a recognizable name into a bad message; error must not echo it.
    msg = base_message().replace("DOE^JANE", "SMITH^ALICE", 1)
    # Make it invalid by breaking OBX-11
    msg = msg.replace("|F\n", "|X\n", 1)
    with pytest.raises(ConversionError) as exc:
        convert(msg)
    text = f"{exc.value.code} {exc.value.message}".upper()
    assert "SMITH" not in text
    assert "ALICE" not in text
    assert "19800101" not in text
    assert "SYN000123" not in text


# --- AC10: logging ---


def test_logging_emits_control_id_and_code_only(caplog):
    lines = base_message().splitlines()
    parts = lines[3].split("|")
    parts[11] = "X"
    lines[3] = "|".join(parts)
    with caplog.at_level(logging.INFO), pytest.raises(ConversionError):
        convert("\n".join(lines))
    # Should have at least one log record referencing MSG0001 and an error code
    assert caplog.records
    all_text = " ".join(r.getMessage() for r in caplog.records)
    assert "MSG0001" in all_text
    # Must not contain PHI
    upper = all_text.upper()
    assert "DOE" not in upper
    assert "JANE" not in upper
    assert "19800101" not in upper
    assert "SYN000123" not in upper



def test_custom_field_separator_and_encoding():
    # Custom field separator #, MSH-2 *%!\@ (escape is !)
    msg = (
        "MSH#*%!@#LIS#NORTHVALE#EMR#NORTHVALE#20260115083000##ORU*R01#MSG0001#P#2.5.1\n"
        "PID#1##SYN000123***NORTHVALE*MR##DOE*JANE***##19800101#F\n"
        "OBR#1#ORD001#FIL001#718-7*Hemoglobin*LN###20260115080000\n"
        "OBX#1#ST#NOTE*Text*LN##value!F!more######F\n"
    )
    bundle = convert(msg)
    obs = get_observations(bundle)[0]
    assert obs["valueString"] == "value#more"



def test_nm_ambiguous_unit_rejected():
    lines = base_message().splitlines()
    parts = lines[3].split("|")
    parts[6] = "g/dL^g/dL^UCUM"
    lines[3] = "|".join(parts)
    with pytest.raises(ConversionError) as exc:
        convert("\n".join(lines))
    assert exc.value.code
