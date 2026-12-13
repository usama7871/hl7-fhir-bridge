"""Tests for the zero-dependency web console (TASK 002)."""

from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Iterator

import pytest

from bridge import convert
from bridge.webapp import samples
from bridge.webapp.server import create_server, summarise_bundle


def _serve(httpd) -> threading.Thread:
    thread = threading.Thread(
        target=httpd.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True
    )
    thread.start()
    return thread


@pytest.fixture()
def server() -> Iterator[str]:
    httpd = create_server(port=0, quiet=True)
    thread = _serve(httpd)
    host, port = httpd.server_address[:2]
    try:
        yield f"http://{host}:{port}"
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join(timeout=5)


def _get(base: str, path: str) -> tuple[int, dict[str, str], bytes]:
    try:
        with urllib.request.urlopen(base + path, timeout=5) as response:
            return response.status, dict(response.headers), response.read()
    except urllib.error.HTTPError as exc:
        return exc.code, dict(exc.headers), exc.read()


def _post(base: str, path: str, payload: object) -> tuple[int, bytes]:
    data = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        base + path,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    return _send(request)


def _post_raw(base: str, path: str, data: bytes) -> tuple[int, bytes]:
    request = urllib.request.Request(
        base + path,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    return _send(request)


def _send(request: urllib.request.Request) -> tuple[int, bytes]:
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()


def test_health(server: str) -> None:
    status, _, body = _get(server, "/api/health")
    payload = json.loads(body)
    assert status == 200
    assert payload["ok"] is True
    assert payload["service"] == "hl7-fhir-bridge-web"
    assert payload["version"]


def test_index_page(server: str) -> None:
    status, headers, body = _get(server, "/")
    text = body.decode("utf-8")
    assert status == 200
    assert headers["Content-Type"].startswith("text/html")
    assert "HL7" in text
    assert "Content-Security-Policy" in headers
    assert headers["Content-Security-Policy"].startswith("default-src 'self'")
    assert headers["X-Content-Type-Options"] == "nosniff"


def test_static_asset_content_type(server: str) -> None:
    status, headers, body = _get(server, "/static/app.css")
    assert status == 200
    assert headers["Content-Type"].startswith("text/css")
    assert b"--bg" in body


def test_unknown_route(server: str) -> None:
    status, _, body = _get(server, "/nope")
    payload = json.loads(body)
    assert status == 404
    assert payload["error"]["code"] == "NOT_FOUND"


def test_path_traversal_is_rejected(server: str) -> None:
    for path in ("/static/..%2Fserver.py", "/static/%2e%2e/server.py", "/static/../server.py"):
        status, _, body = _get(server, path)
        assert status == 404, path
        assert json.loads(body)["error"]["code"] == "NOT_FOUND"


def test_samples_endpoint(server: str) -> None:
    status, _, body = _get(server, "/api/samples")
    payload = json.loads(body)
    assert status == 200
    assert payload["ok"] is True
    assert len(payload["samples"]) >= 3
    for sample in payload["samples"]:
        assert sample["id"] and sample["label"] and sample["message"]
        assert sample["message"].startswith("MSH")


def test_convert_success(server: str) -> None:
    message = samples.SAMPLE_MESSAGES[0]["message"]
    status, body = _post(server, "/api/convert", {"message": message})
    payload = json.loads(body)

    assert status == 200
    assert payload["ok"] is True
    assert payload["bundle"]["resourceType"] == "Bundle"
    assert payload["bundle"]["type"] == "transaction"

    summary = payload["summary"]
    assert summary["total"] == 4
    assert summary["counts"] == {"Patient": 1, "DiagnosticReport": 1, "Observation": 2}
    assert summary["patient"]["display"] == "JANE DOE"
    assert summary["patient"]["mrn"] == "SYN000123"
    assert summary["report"]["status"] == "final"
    assert [obs["code"]["code"] for obs in summary["observations"]] == ["718-7", "6690-2"]
    assert summary["observations"][1]["flag"] == "H"
    assert summary["observations"][0]["value"] == 13.5
    assert summary["observations"][0]["range"]["high"] == 16

    assert payload["meta"]["resources"] == 4
    assert payload["meta"]["messageChars"] == len(message)
    assert payload["meta"]["durationMs"] >= 0


def test_convert_rejection_is_422(server: str) -> None:
    status, body = _post(server, "/api/convert", {"message": "NOT AN HL7 MESSAGE"})
    payload = json.loads(body)
    assert status == 422
    assert payload["ok"] is False
    assert payload["error"]["code"] == "MISSING_MSH"
    assert "message" in payload["error"]


def test_convert_rejects_unsupported_message_type(server: str) -> None:
    message = samples.SAMPLE_MESSAGES[0]["message"].replace("ORU^R01", "ADT^A01")
    status, body = _post(server, "/api/convert", {"message": message})
    payload = json.loads(body)
    assert status == 422
    assert payload["error"]["code"] == "UNSUPPORTED_MESSAGE"


def test_batch_conversion_mixed_results(server: str) -> None:
    good = samples.SAMPLE_MESSAGES[0]["message"]
    status, body = _post(
        server,
        "/api/convert-batch",
        {
            "messages": [
                {"name": "good.hl7", "message": good},
                {"name": "bad.hl7", "message": "NOT AN HL7 MESSAGE"},
            ]
        },
    )
    payload = json.loads(body)

    assert status == 200
    assert payload["ok"] is True
    results = payload["results"]
    assert [item["ok"] for item in results] == [True, False]
    assert results[0]["name"] == "good.hl7"
    assert results[0]["summary"]["total"] == 4
    assert results[0]["meta"]["resources"] == 4
    assert "bundle" in results[0]
    assert results[1]["error"]["code"] == "MISSING_MSH"
    assert "bundle" not in results[1]
    assert payload["meta"]["count"] == 2
    assert payload["meta"]["succeeded"] == 1
    assert payload["meta"]["failed"] == 1


def test_batch_defaults_missing_name(server: str) -> None:
    status, body = _post(
        server,
        "/api/convert-batch",
        {"messages": [{"message": samples.SAMPLE_MESSAGES[0]["message"]}]},
    )
    payload = json.loads(body)
    assert status == 200
    assert payload["results"][0]["name"] == "message 1"
    assert payload["results"][0]["ok"] is True


def test_batch_requires_non_empty_messages(server: str) -> None:
    for payload in ({}, {"messages": []}, {"messages": "nope"}, {"messages": [42]}):
        status, body = _post(server, "/api/convert-batch", payload)
        parsed = json.loads(body)
        assert status == 400, payload
        assert parsed["error"]["code"] == "INVALID_REQUEST", payload
        assert "messages" in parsed["error"]["message"]


def test_batch_rejects_more_than_limit(server: str) -> None:
    items = [{"name": f"{index}.hl7", "message": "MSH|"} for index in range(51)]
    status, body = _post(server, "/api/convert-batch", {"messages": items})
    payload = json.loads(body)
    assert status == 400
    assert payload["error"]["code"] == "INVALID_REQUEST"
    assert "50" in payload["error"]["message"]


def test_batch_rejects_bad_item_shape(server: str) -> None:
    status, body = _post(
        server, "/api/convert-batch", {"messages": [{"name": "x.hl7", "message": 42}]}
    )
    payload = json.loads(body)
    assert status == 400
    assert payload["error"]["code"] == "INVALID_REQUEST"
    assert "messages[0]" in payload["error"]["message"]


def test_invalid_json_is_400(server: str) -> None:
    status, body = _post_raw(server, "/api/convert", b'{"message": ')
    payload = json.loads(body)
    assert status == 400
    assert payload["error"]["code"] == "INVALID_JSON"


def test_missing_message_field_is_400(server: str) -> None:
    status, body = _post(server, "/api/convert", {"message": 42})
    payload = json.loads(body)
    assert status == 400
    assert payload["error"]["code"] == "INVALID_REQUEST"


def test_payload_too_large_is_413() -> None:
    httpd = create_server(port=0, quiet=True, max_body=64)
    thread = _serve(httpd)
    host, port = httpd.server_address[:2]
    try:
        status, body = _post(
            f"http://{host}:{port}", "/api/convert", {"message": "MSH|" + "x" * 200}
        )
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join(timeout=5)
    payload = json.loads(body)
    assert status == 413
    assert payload["error"]["code"] == "PAYLOAD_TOO_LARGE"


def test_access_log_never_contains_message_content(capsys: pytest.CaptureFixture[str]) -> None:
    httpd = create_server(port=0, quiet=False)
    thread = _serve(httpd)
    host, port = httpd.server_address[:2]
    sentinel = "SENTINELPHINAME"
    message = samples.SAMPLE_MESSAGES[0]["message"].replace("DOE^JANE", f"{sentinel}^JANE")
    try:
        status, _ = _post(f"http://{host}:{port}", "/api/convert", {"message": message})
        assert status == 200
        deadline = time.monotonic() + 2
        captured = ""
        while time.monotonic() < deadline:
            captured += capsys.readouterr().err
            if "/api/convert" in captured:
                break
            time.sleep(0.02)
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join(timeout=5)

    assert "/api/convert" in captured
    assert sentinel not in captured
    assert "JANE" not in captured


def test_summarise_bundle_shape() -> None:
    message = samples.SAMPLE_MESSAGES[1]["message"]
    summary = summarise_bundle(convert(message))
    assert summary["bundleType"] == "transaction"
    assert summary["patient"]["display"] == "SAM KHAN"
    assert summary["patient"]["gender"] == "male"
    assert summary["report"]["status"] == "final"
    assert summary["report"]["code"]["code"] == "24323-8"
    assert len(summary["observations"]) == 3
    flags = [obs["flag"] for obs in summary["observations"]]
    assert flags == ["H", "L", "L"]
    assert summary["observations"][0]["unit"] == "mmol/L"
