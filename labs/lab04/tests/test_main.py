"""Тести командного інтерфейсу (інтеграція модулів без мережі)."""

import json
from unittest.mock import Mock

import pytest
import requests

from labs.lab04 import api_client
from labs.lab04 import main as cli

CVE_ID = "CVE-2099-10001"
FAKE_KEY = "fake-secret-key-42"


@pytest.fixture
def no_fetch(monkeypatch) -> Mock:
    """Будь-яке звернення до мережевого клієнта провалить тест."""
    fake = Mock(side_effect=AssertionError("мережевий запит не очікувався"))
    monkeypatch.setattr(api_client, "fetch_response", fake)
    return fake


def run(capsys, argv: list[str]) -> tuple[int, str, str]:
    code = cli.main(argv)
    out, err = capsys.readouterr()
    return code, out, err


# --- Локальний режим -------------------------------------------------------


def test_local_run_prints_report(capsys, sample_path, no_fetch):
    code, out, err = run(capsys, ["--cve", CVE_ID, "--input", str(sample_path)])

    assert code == 0
    assert err == ""
    assert json.loads(out) == {
        "cve_id": "CVE-2099-10001",
        "variant": 5,
        "description": "Synthetic vulnerability for offline API testing.",
        "vuln_status": "Analyzed",
        "cvss_version": "3.1",
        "score": 9.8,
        "score_source": "nvd@nist.gov",
        "vector": "CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H",
        "rule": {
            "threshold": 7.0,
            "field": "confidentialityImpact",
            "expected": "HIGH",
        },
        "observed": "HIGH",
        "decision": "review",
    }
    no_fetch.assert_not_called()


def test_local_run_keeps_non_ascii(capsys, tmp_path, payload, no_fetch):
    payload["vulnerabilities"][0]["cve"]["descriptions"] = [
        {"lang": "en", "value": "Опис — тест"}
    ]
    path = tmp_path / "uk.json"
    path.write_text(json.dumps(payload), encoding="utf-8")

    code, out, _ = run(capsys, ["--cve", CVE_ID, "--input", str(path)])
    assert code == 0
    assert "Опис — тест" in out


def test_local_not_found_exits_zero(capsys, tmp_path, no_fetch):
    path = tmp_path / "empty.json"
    path.write_text('{"vulnerabilities": []}', encoding="utf-8")

    code, out, err = run(capsys, ["--cve", CVE_ID, "--input", str(path)])
    assert code == 0
    assert err == ""
    assert json.loads(out)["decision"] == "not_found"


def test_local_insufficient_data_exits_zero(capsys, tmp_path, payload, no_fetch):
    del payload["vulnerabilities"][0]["cve"]["metrics"]
    path = tmp_path / "no_metrics.json"
    path.write_text(json.dumps(payload), encoding="utf-8")

    code, out, _ = run(capsys, ["--cve", CVE_ID, "--input", str(path)])
    assert code == 0
    assert json.loads(out)["decision"] == "insufficient_data"


@pytest.mark.parametrize(
    "content",
    [b"{not json", b"", '{"a": 1}'.encode("utf-16")],
    ids=["broken-json", "empty-file", "not-utf8"],
)
def test_local_invalid_file_exits_one(capsys, tmp_path, no_fetch, content):
    path = tmp_path / "bad.json"
    path.write_bytes(content)

    code, out, err = run(capsys, ["--cve", CVE_ID, "--input", str(path)])
    assert code == 1
    assert out == ""
    assert err.startswith("Помилка:")
    assert "Traceback" not in err


def test_local_missing_file_exits_one(capsys, tmp_path, no_fetch):
    code, out, err = run(
        capsys, ["--cve", CVE_ID, "--input", str(tmp_path / "missing.json")]
    )
    assert code == 1
    assert out == ""
    assert "файл не знайдено" in err


def test_local_directory_instead_of_file_exits_one(capsys, tmp_path, no_fetch):
    code, out, err = run(capsys, ["--cve", CVE_ID, "--input", str(tmp_path)])
    assert code == 1
    assert out == ""
    assert err.startswith("Помилка:")


def test_local_invalid_structure_exits_one(capsys, tmp_path, payload, no_fetch):
    cvss = payload["vulnerabilities"][0]["cve"]["metrics"]["cvssMetricV31"][0]
    cvss["cvssData"]["confidentialityImpact"] = None
    path = tmp_path / "bad_field.json"
    path.write_text(json.dumps(payload), encoding="utf-8")

    code, out, err = run(capsys, ["--cve", CVE_ID, "--input", str(path)])
    assert code == 1
    assert out == ""
    assert "некоректні дані" in err


def test_local_id_mismatch_exits_one(capsys, sample_path, no_fetch):
    code, out, _ = run(capsys, ["--cve", "CVE-2099-10002", "--input", str(sample_path)])
    assert code == 1
    assert out == ""


# --- Мережевий режим (підміна) ---------------------------------------------


def test_network_mode_uses_fetch(capsys, monkeypatch, payload):
    fake = Mock(return_value=payload)
    monkeypatch.setattr(api_client, "fetch_response", fake)

    code, out, _ = run(capsys, ["--cve", CVE_ID])
    assert code == 0
    assert json.loads(out)["decision"] == "review"
    fake.assert_called_once_with(CVE_ID)


def test_network_empty_result_is_not_http_error(capsys, monkeypatch):
    response = Mock(spec=requests.Response)
    response.status_code = 200
    response.json.return_value = {"totalResults": 0, "vulnerabilities": []}
    monkeypatch.setattr(api_client.requests, "get", Mock(return_value=response))

    code, out, _ = run(capsys, ["--cve", CVE_ID])
    assert code == 0
    assert json.loads(out)["decision"] == "not_found"


@pytest.mark.parametrize(
    "exc, fragment",
    [
        (requests.exceptions.ConnectTimeout("t"), "час очікування"),
        (requests.exceptions.ReadTimeout("t"), "час очікування"),
        (requests.exceptions.ConnectionError("c"), "з'єднатися"),
    ],
)
def test_network_errors_exit_one(capsys, monkeypatch, exc, fragment):
    monkeypatch.setenv("NVD_API_KEY", FAKE_KEY)
    monkeypatch.setattr(api_client.requests, "get", Mock(side_effect=exc))

    code, out, err = run(capsys, ["--cve", CVE_ID])
    assert code == 1
    assert out == ""
    assert fragment in err
    assert FAKE_KEY not in err


@pytest.mark.parametrize("status", [404, 500])
def test_http_error_exits_one_with_status(capsys, monkeypatch, status):
    monkeypatch.setenv("NVD_API_KEY", FAKE_KEY)
    response = Mock(spec=requests.Response)
    response.status_code = status
    response.text = "SECRET BODY"
    response.raise_for_status.side_effect = requests.exceptions.HTTPError(
        "boom", response=response
    )
    monkeypatch.setattr(api_client.requests, "get", Mock(return_value=response))

    code, out, err = run(capsys, ["--cve", CVE_ID])
    assert code == 1
    assert out == ""
    assert str(status) in err
    assert "SECRET BODY" not in err
    assert FAKE_KEY not in err


def test_redirect_status_exits_one(capsys, monkeypatch):
    response = Mock(spec=requests.Response)
    response.status_code = 301
    monkeypatch.setattr(api_client.requests, "get", Mock(return_value=response))

    code, _, err = run(capsys, ["--cve", CVE_ID])
    assert code == 1
    assert "301" in err


def test_invalid_json_response_exits_one(capsys, monkeypatch):
    response = Mock(spec=requests.Response)
    response.status_code = 200
    response.json.side_effect = requests.exceptions.JSONDecodeError(
        "Invalid JSON", "{", 1
    )
    monkeypatch.setattr(api_client.requests, "get", Mock(return_value=response))

    code, out, err = run(capsys, ["--cve", CVE_ID])
    assert code == 1
    assert out == ""
    assert "JSON" in err


# --- Аргументи та номер варіанта -------------------------------------------


@pytest.mark.parametrize(
    "cve_id",
    [
        "cve-2021-44228",
        "CVE-21-44228",
        "CVE-2021-442",
        "CVE-2021-44228 ",
        "CVE-2021-44228x",
        "XCVE-2021-44228",
        "",
    ],
)
def test_invalid_cve_format_exits_two(capsys, no_fetch, cve_id):
    code, out, err = run(capsys, ["--cve", cve_id])
    assert code == 2
    assert out == ""
    assert "шаблону" in err
    no_fetch.assert_not_called()


def test_long_cve_number_is_accepted(capsys, monkeypatch):
    monkeypatch.setattr(
        api_client, "fetch_response", Mock(return_value={"vulnerabilities": []})
    )
    code, _, _ = run(capsys, ["--cve", "CVE-2024-1234567"])
    assert code == 0


def test_missing_cve_argument_exits_two(capsys):
    with pytest.raises(SystemExit) as exc_info:
        cli.main([])
    assert exc_info.value.code == 2
    assert "--cve" in capsys.readouterr().err


@pytest.mark.parametrize("variant", [0, 16, True, "5", 5.0, None])
def test_invalid_variant_exits_two(capsys, monkeypatch, sample_path, variant):
    monkeypatch.setattr(cli, "VARIANT_NUMBER", variant)
    code, out, err = run(capsys, ["--cve", CVE_ID, "--input", str(sample_path)])
    assert code == 2
    assert out == ""
    assert "VARIANT_NUMBER" in err


def test_other_variant_via_monkeypatch(capsys, monkeypatch, sample_path):
    monkeypatch.setattr(cli, "VARIANT_NUMBER", 12)
    code, out, _ = run(capsys, ["--cve", CVE_ID, "--input", str(sample_path)])
    report = json.loads(out)
    assert code == 0
    assert report["variant"] == 12
    assert report["observed"] == "HIGH"
    assert report["decision"] == "other"
