"""Pure HL7 v2.5.1 ORU^R01 parser.

No I/O. Returns structured data or raises ConversionError.
"""

from __future__ import annotations

from dataclasses import dataclass

from .errors import ConversionError


@dataclass
class ParsedMessage:
    msh: dict
    pid: dict
    obr: dict
    obx: list[dict]
    control_id: str | None
    encoding: EncodingChars


@dataclass
class EncodingChars:
    field: str
    component: str
    repetition: str
    escape: str
    subcomponent: str


REQUIRED_SEGMENTS = {"MSH", "PID", "OBR", "OBX"}
ALLOWED_SEGMENTS = {"MSH", "PID", "OBR", "OBX"}


def parse_message(message: str) -> ParsedMessage:
    if not isinstance(message, str) or not message.strip():
        raise ConversionError("EMPTY_MESSAGE", "Message is empty")

    raw_segments = _split_segments(message)
    if not raw_segments:
        raise ConversionError("EMPTY_MESSAGE", "Message is empty")

    first = raw_segments[0]
    if not first.startswith("MSH") or len(first) < 4:
        raise ConversionError("MISSING_MSH", "Message must start with MSH segment")

    field_sep = first[3]
    if not field_sep:
        raise ConversionError("BAD_MSH", "Missing field separator")

    # MSH-2 is the 4 chars immediately after field separator
    msh2 = _extract_msh2(first, field_sep)
    enc = _parse_encoding_chars(field_sep, msh2)

    segments: list[tuple[str, list[str]]] = []
    for raw in raw_segments:
        if not raw:
            continue
        name = raw[:3]
        if name not in ALLOWED_SEGMENTS:
            raise ConversionError("UNKNOWN_SEGMENT", f"Unsupported segment type: {name}")
        fields = _split_fields(raw, enc, segment_name=name)
        segments.append((name, fields))

    by_name: dict[str, list[list[str]]] = {}
    for name, fields in segments:
        by_name.setdefault(name, []).append(fields)

    for name in ("MSH", "PID", "OBR"):
        if name not in by_name:
            raise ConversionError("MISSING_SEGMENT", f"Missing required segment: {name}")
        if len(by_name[name]) != 1:
            raise ConversionError("DUPLICATE_SEGMENT", f"Duplicate segment: {name}")
    if "OBX" not in by_name or len(by_name["OBX"]) == 0:
        raise ConversionError("NO_OBSERVATIONS", "At least one OBX segment is required")

    msh = _parse_msh(by_name["MSH"][0], enc)
    pid = _parse_pid(by_name["PID"][0], enc)
    obr = _parse_obr(by_name["OBR"][0], enc)
    obx = [_parse_obx(f, enc, i) for i, f in enumerate(by_name["OBX"], start=1)]

    control_id = msh.get("control_id")
    return ParsedMessage(msh=msh, pid=pid, obr=obr, obx=obx, control_id=control_id, encoding=enc)


def _split_segments(message: str) -> list[str]:
    # Handle \r\n, \r, \n; ignore empty trailing segments.
    normalized = message.replace("\r\n", "\n").replace("\r", "\n")
    return [s for s in normalized.split("\n") if s != ""]


def _extract_msh2(raw_msh: str, field_sep: str) -> str:
    # raw_msh starts: MSH<sep><MSH-2><sep>...
    rest = raw_msh[4:]  # after 'MSH' + sep
    # MSH-2 is up to next field sep
    idx = rest.find(field_sep)
    if idx == -1:
        # could be just MSH|^~\&
        return rest
    return rest[:idx]


def _parse_encoding_chars(field_sep: str, msh2: str) -> EncodingChars:
    if len(msh2) != 4:
        raise ConversionError("BAD_ENCODING", "MSH-2 must contain exactly 4 encoding characters")
    comp, rep, esc, sub = msh2[0], msh2[1], msh2[2], msh2[3]
    chars = {field_sep, comp, rep, esc, sub}
    if len(chars) != 5:
        raise ConversionError("BAD_ENCODING", "Encoding characters must be distinct")
    return EncodingChars(
        field=field_sep, component=comp, repetition=rep, escape=esc, subcomponent=sub
    )


def _split_fields(raw_segment: str, enc: EncodingChars, segment_name: str | None = None) -> list[str]:
    # Split by field separator. For MSH, MSH-2 declares the escape char so we
    # must not interpret escape sequences while splitting the MSH segment.
    fields: list[str] = []
    current: list[str] = []
    in_escape = False
    check_escape = segment_name != "MSH"
    i = 0
    while i < len(raw_segment):
        ch = raw_segment[i]
        if check_escape and ch == enc.escape:
            current.append(ch)
            in_escape = not in_escape
            i += 1
            continue
        if ch == enc.field and not in_escape:
            fields.append("".join(current))
            current = []
            i += 1
            continue
        current.append(ch)
        i += 1
    fields.append("".join(current))
    if in_escape:
        raise ConversionError("BAD_ESCAPE", "Unterminated escape sequence")
    return fields


def _unescape(value: str, enc: EncodingChars) -> str:
    if enc.escape not in value:
        return value
    out: list[str] = []
    i = 0
    while i < len(value):
        ch = value[i]
        if ch != enc.escape:
            out.append(ch)
            i += 1
            continue
        # find closing escape
        j = value.find(enc.escape, i + 1)
        if j == -1:
            raise ConversionError("BAD_ESCAPE", "Unterminated escape sequence")
        seq = value[i + 1 : j]
        out.append(_decode_escape(seq, enc))
        i = j + 1
    return "".join(out)


def _decode_escape(seq: str, enc: EncodingChars) -> str:
    mapping = {
        "F": enc.field,
        "S": enc.component,
        "T": enc.subcomponent,
        "R": enc.repetition,
        "E": enc.escape,
    }
    if seq in mapping:
        return mapping[seq]
    raise ConversionError("BAD_ESCAPE", f"Unsupported escape sequence: {enc.escape}{seq}{enc.escape}")


def _split_repetitions(value: str, enc: EncodingChars) -> list[str]:
    reps: list[str] = []
    current: list[str] = []
    in_escape = False
    for ch in value:
        if ch == enc.escape:
            in_escape = not in_escape
            current.append(ch)
            continue
        if ch == enc.repetition and not in_escape:
            reps.append("".join(current))
            current = []
            continue
        current.append(ch)
    reps.append("".join(current))
    if in_escape:
        raise ConversionError("BAD_ESCAPE", "Unterminated escape sequence")
    return reps


def _split_components(value: str, enc: EncodingChars) -> list[str]:
    comps: list[str] = []
    current: list[str] = []
    in_escape = False
    for ch in value:
        if ch == enc.escape:
            in_escape = not in_escape
            current.append(ch)
            continue
        if ch == enc.component and not in_escape:
            comps.append("".join(current))
            current = []
            continue
        current.append(ch)
    comps.append("".join(current))
    if in_escape:
        raise ConversionError("BAD_ESCAPE", "Unterminated escape sequence")
    return comps


def _get_field(fields: list[str], index: int) -> str:
    # index is 1-based HL7 field number for the segment.
    # For MSH, fields list is ["MSH", encoding_chars, MSH-3, ...] so MSH-n is at n-1
    # except MSH-1 is the separator (not stored as a normal field here).
    if index < 0:
        return ""
    if index >= len(fields):
        return ""
    return fields[index]


def _require_single(value: str, enc: EncodingChars, field_name: str) -> str:
    reps = _split_repetitions(value, enc)
    if len(reps) != 1:
        raise ConversionError("BAD_REPETITION", f"Unexpected repetition in {field_name}")
    return reps[0]


def _msh_field(fields: list[str], n: int) -> str:
    # MSH-n is at index n-1 because MSH-1 (separator) is not stored as an element.
    idx = n - 1
    if idx < 0 or idx >= len(fields):
        return ""
    return fields[idx]


def _parse_msh(fields: list[str], enc: EncodingChars) -> dict:
    # fields: [MSH, MSH-2, MSH-3, ..., MSH-12, ...]
    if len(fields) < 12:
        raise ConversionError("MALFORMED_SEGMENT", "MSH segment is incomplete")
    msh9_raw = _require_single(_msh_field(fields, 9), enc, "MSH-9")
    msh9_comps = _split_components(msh9_raw, enc)
    msg_type = _unescape(msh9_comps[0] if len(msh9_comps) > 0 else "", enc)
    trigger = _unescape(msh9_comps[1] if len(msh9_comps) > 1 else "", enc)
    if msg_type != "ORU" or trigger != "R01":
        raise ConversionError("UNSUPPORTED_MESSAGE", "Only ORU^R01 is supported")
    version = _unescape(_require_single(_msh_field(fields, 12), enc, "MSH-12"), enc)
    if version != "2.5.1":
        raise ConversionError("UNSUPPORTED_VERSION", "Only HL7 v2.5.1 is supported")
    control_id = _unescape(_require_single(_msh_field(fields, 10), enc, "MSH-10"), enc)
    return {
        "type": msg_type,
        "trigger": trigger,
        "version": version,
        "control_id": control_id,
    }


def _parse_pid(fields: list[str], enc: EncodingChars) -> dict:
    # PID fields: PID-1 at index 1 ... PID-3 at 3, PID-5 at 5, PID-7 at 7, PID-8 at 8
    if len(fields) < 9:
        raise ConversionError("MALFORMED_SEGMENT", "PID segment is incomplete")
    pid3_raw = _require_single(_get_field(fields, 3), enc, "PID-3")
    pid5_raw = _require_single(_get_field(fields, 5), enc, "PID-5")
    pid7_raw = _require_single(_get_field(fields, 7), enc, "PID-7")
    pid8_raw = _require_single(_get_field(fields, 8), enc, "PID-8")
    return {
        "identifier": _parse_cx(pid3_raw, enc, "PID-3"),
        "name": _parse_xpn(pid5_raw, enc),
        "birth_date": _unescape(pid7_raw, enc),
        "sex": _unescape(pid8_raw, enc),
    }


def _parse_obr(fields: list[str], enc: EncodingChars) -> dict:
    # OBR-1 index 1, OBR-2 2, OBR-3 3, OBR-4 4, OBR-7 7
    if len(fields) < 5:
        raise ConversionError("MALFORMED_SEGMENT", "OBR segment is incomplete")
    obr4_raw = _require_single(_get_field(fields, 4), enc, "OBR-4")
    obr2 = _unescape(_require_single(_get_field(fields, 2), enc, "OBR-2"), enc)
    obr3 = _unescape(_require_single(_get_field(fields, 3), enc, "OBR-3"), enc)
    obr7 = _unescape(_require_single(_get_field(fields, 7) if len(fields) > 7 else "", enc, "OBR-7"), enc)
    return {
        "placer_order": obr2,
        "filler_order": obr3,
        "code": _parse_coded(obr4_raw, enc, "OBR-4"),
        "observation_datetime": obr7,
    }


def _parse_obx(fields: list[str], enc: EncodingChars, index: int) -> dict:
    # OBX-1 index 1 ... OBX-11 index 11
    if len(fields) < 12:
        # may be short but OBX-11 is at 11; require up to 12
        # allow shorter if fields after are absent? better require 12 for safety
        raise ConversionError("MALFORMED_SEGMENT", f"OBX segment {index} is incomplete")
    obx2 = _unescape(_require_single(_get_field(fields, 2), enc, f"OBX-{index}-2"), enc)
    obx3_raw = _require_single(_get_field(fields, 3), enc, f"OBX-{index}-3")
    obx5_raw = _require_single(_get_field(fields, 5), enc, f"OBX-{index}-5")
    obx6_raw = _require_single(_get_field(fields, 6), enc, f"OBX-{index}-6")
    obx7_raw = _require_single(_get_field(fields, 7), enc, f"OBX-{index}-7")
    obx8_raw = _require_single(_get_field(fields, 8), enc, f"OBX-{index}-8")
    obx11_raw = _require_single(_get_field(fields, 11), enc, f"OBX-{index}-11")
    return {
        "set_id": _unescape(_require_single(_get_field(fields, 1), enc, f"OBX-{index}-1"), enc),
        "value_type": obx2,
        "code": _parse_coded(obx3_raw, enc, f"OBX-{index}-3"),
        "value": _unescape(obx5_raw, enc),
        "units": _parse_units(obx6_raw, enc, f"OBX-{index}-6"),
        "reference_range": _unescape(obx7_raw, enc),
        "interpretation": _unescape(obx8_raw, enc),
        "status": _unescape(obx11_raw, enc),
    }


def _parse_coded(raw: str, enc: EncodingChars, field_name: str) -> dict:
    comps = _split_components(raw, enc)
    code = _unescape(comps[0] if len(comps) > 0 else "", enc)
    display = _unescape(comps[1] if len(comps) > 1 else "", enc)
    system = _unescape(comps[2] if len(comps) > 2 else "", enc)
    if not code:
        raise ConversionError("MISSING_CODE", f"Missing code in {field_name}")
    if system != "LN":
        raise ConversionError("UNSUPPORTED_CODING_SYSTEM", f"Unsupported coding system in {field_name}")
    return {"code": code, "display": display, "system": system}


def _parse_units(raw: str, enc: EncodingChars, field_name: str) -> str:
    comps = _split_components(raw, enc)
    if len(comps) > 1 and any(c != "" for c in comps[1:]):
        raise ConversionError("AMBIGUOUS_UNIT", f"Ambiguous unit encoding in {field_name}")
    return _unescape(comps[0] if comps else "", enc)


def _parse_cx(raw: str, enc: EncodingChars, field_name: str) -> dict:
    comps = _split_components(raw, enc)
    value = _unescape(comps[0] if len(comps) > 0 else "", enc)
    if not value:
        raise ConversionError("MISSING_IDENTIFIER", f"Missing identifier in {field_name}")
    # CX: id ^^ ^assigning authority^type...
    assigning = ""
    id_type = ""
    if len(comps) > 3:
        assigning = _unescape(comps[3], enc)
    if len(comps) > 4:
        id_type = _unescape(comps[4], enc)
    return {"value": value, "assigning_authority": assigning, "type": id_type}


def _parse_xpn(raw: str, enc: EncodingChars) -> dict:
    comps = _split_components(raw, enc)
    family = _unescape(comps[0] if len(comps) > 0 else "", enc)
    given = _unescape(comps[1] if len(comps) > 1 else "", enc)
    return {"family": family, "given": given}
