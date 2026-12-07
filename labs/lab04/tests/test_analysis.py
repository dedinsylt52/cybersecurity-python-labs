"""Модульні тести перевірки даних і правила варіанта 5.

Варіант 5: score >= 7.0 і confidentialityImpact == "HIGH".
"""

import copy
import math

import pytest

from labs.lab04.analysis import build_report, extract_record

CVE_ID = "CVE-2099-10001"
VARIANT = 5
RULE_V5 = {"threshold": 7.0, "field": "confidentialityImpact", "expected": "HIGH"}


def analyze(payload: dict, variant: int = VARIANT) -> dict:
    """Повний ланцюжок: перевірка відповіді та звіт."""
    return build_report(extract_record(payload, CVE_ID), CVE_ID, variant)


# --- Синтетичний файл ------------------------------------------------------


def test_sample_report_for_variant_5(payload):
    assert analyze(payload) == {
        "cve_id": "CVE-2099-10001",
        "variant": 5,
        "description": "Synthetic vulnerability for offline API testing.",
        "vuln_status": "Analyzed",
        "cvss_version": "3.1",
        "score": 9.8,
        "score_source": "nvd@nist.gov",
        "vector": "CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H",
        "rule": RULE_V5,
        "observed": "HIGH",
        "decision": "review",
    }


@pytest.mark.parametrize(
    "variant, expected",
    [(v, "review") for v in range(1, 8)] + [(v, "other") for v in range(8, 16)],
)
def test_sample_decision_for_every_variant(payload, variant, expected):
    assert analyze(payload, variant)["decision"] == expected


def test_extract_record_does_not_modify_payload(payload):
    original = copy.deepcopy(payload)
    analyze(payload)
    assert payload == original


# --- Межа порога та ознака варіанта ----------------------------------------


@pytest.mark.parametrize(
    "score, expected",
    [
        (6.9, "other"),  # нижче порога
        (7.0, "review"),  # рівно на порозі: >=, а не >
        (7.1, "review"),  # вище порога
        (0, "other"),
        (10, "review"),
    ],
)
def test_threshold_boundary_with_high_confidentiality(
    payload, primary_data, score, expected
):
    primary_data["baseScore"] = score
    assert analyze(payload)["decision"] == expected


@pytest.mark.parametrize("impact", ["LOW", "NONE"])
def test_other_impact_with_high_score_gives_other(payload, primary_data, impact):
    primary_data["confidentialityImpact"] = impact
    report = analyze(payload)
    assert report["score"] == 9.8
    assert report["observed"] == impact
    assert report["decision"] == "other"


# --- Стани not_found / rejected / insufficient_data ------------------------


def test_empty_result_is_not_found(payload):
    payload["vulnerabilities"] = []
    assert extract_record(payload, CVE_ID) is None
    assert analyze(payload) == {
        "cve_id": CVE_ID,
        "variant": 5,
        "description": None,
        "vuln_status": None,
        "cvss_version": None,
        "score": None,
        "score_source": None,
        "vector": None,
        "rule": RULE_V5,
        "observed": None,
        "decision": "not_found",
    }


def test_rejected_ignores_high_score(payload, cve):
    cve["vulnStatus"] = "Rejected"
    report = analyze(payload)
    assert report["decision"] == "rejected"
    assert report["vuln_status"] == "Rejected"
    assert report["description"] == "Synthetic vulnerability for offline API testing."
    for key in ("cvss_version", "score", "score_source", "vector", "observed"):
        assert report[key] is None


def test_rejected_does_not_validate_metrics(payload, cve):
    cve["vulnStatus"] = "Rejected"
    cve["metrics"] = None
    assert analyze(payload)["decision"] == "rejected"


def test_missing_status_gives_insufficient_data(payload, cve):
    del cve["vulnStatus"]
    cve["metrics"] = "не аналізується"
    report = analyze(payload)
    assert report["decision"] == "insufficient_data"
    assert report["vuln_status"] is None
    assert report["score"] is None
    assert report["observed"] is None


@pytest.mark.parametrize(
    "mutate",
    [
        lambda cve: cve.pop("metrics"),
        lambda cve: cve["metrics"].pop("cvssMetricV31"),
        lambda cve: cve["metrics"].update(cvssMetricV31=[]),
    ],
    ids=["no-metrics", "no-cvssMetricV31", "empty-cvssMetricV31"],
)
def test_missing_v31_score_gives_insufficient_data(payload, cve, mutate):
    mutate(cve)
    report = analyze(payload)
    assert report["decision"] == "insufficient_data"
    assert report["vuln_status"] == "Analyzed"
    assert report["score"] is None


def test_only_other_cvss_version_gives_insufficient_data(payload, cve):
    cve["metrics"] = {"cvssMetricV2": [{"cvssData": {"baseScore": 10.0}}]}
    assert analyze(payload)["decision"] == "insufficient_data"


def test_missing_variant_field_gives_insufficient_data(payload, primary_data):
    del primary_data["confidentialityImpact"]
    report = analyze(payload)
    assert report["decision"] == "insufficient_data"
    assert report["score"] == 9.8
    assert report["observed"] is None


# --- Некоректні дані -> ValueError -----------------------------------------


@pytest.mark.parametrize("value", [None, "high", "MEDIUM", 1, ["HIGH"]])
def test_invalid_variant_field_raises(payload, primary_data, value):
    primary_data["confidentialityImpact"] = value
    with pytest.raises(ValueError):
        analyze(payload)


@pytest.mark.parametrize(
    "score", ["9.8", True, False, None, math.nan, math.inf, -0.1, 10.1, [9.8]]
)
def test_invalid_base_score_raises(payload, primary_data, score):
    primary_data["baseScore"] = score
    with pytest.raises(ValueError):
        analyze(payload)


def test_missing_base_score_raises(payload, primary_data):
    del primary_data["baseScore"]
    with pytest.raises(ValueError):
        analyze(payload)


@pytest.mark.parametrize(
    "mutate",
    [
        lambda cve: cve.update(metrics=None),
        lambda cve: cve.update(metrics=[]),
        lambda cve: cve["metrics"].update(cvssMetricV31=None),
        lambda cve: cve["metrics"].update(cvssMetricV31={}),
        lambda cve: cve["metrics"]["cvssMetricV31"].append("bad"),
        lambda cve: cve["metrics"]["cvssMetricV31"][0].pop("cvssData"),
        lambda cve: cve["metrics"]["cvssMetricV31"][0].update(cvssData=None),
        lambda cve: cve["metrics"]["cvssMetricV31"][0]["cvssData"].update(
            version="3.0"
        ),
        lambda cve: cve["metrics"]["cvssMetricV31"][0]["cvssData"].update(
            vectorString=""
        ),
        lambda cve: cve["metrics"]["cvssMetricV31"][0].update(source=None),
        lambda cve: cve.update(vulnStatus=""),
        lambda cve: cve.update(vulnStatus=None),
        lambda cve: cve.update(descriptions="text"),
        lambda cve: cve.update(descriptions=[{"lang": "en"}]),
        lambda cve: cve.update(id="CVE-2099-99999"),
    ],
    ids=[
        "metrics-null",
        "metrics-list",
        "v31-null",
        "v31-dict",
        "v31-item-not-dict",
        "no-cvssData",
        "cvssData-null",
        "version-3.0",
        "vector-empty",
        "source-null",
        "status-empty",
        "status-null",
        "descriptions-not-list",
        "description-without-value",
        "id-mismatch",
    ],
)
def test_broken_structure_raises(payload, cve, mutate):
    mutate(cve)
    with pytest.raises(ValueError):
        analyze(payload)


@pytest.mark.parametrize(
    "bad_payload",
    [
        [],
        "text",
        None,
        {},
        {"vulnerabilities": None},
        {"vulnerabilities": {}},
        {"vulnerabilities": ["x"]},
        {"vulnerabilities": [{"cve": None}]},
        {"vulnerabilities": [{}]},
    ],
)
def test_invalid_payload_raises(bad_payload):
    with pytest.raises(ValueError):
        extract_record(bad_payload, CVE_ID)


def test_more_than_one_vulnerability_raises(payload):
    payload["vulnerabilities"].append(copy.deepcopy(payload["vulnerabilities"][0]))
    with pytest.raises(ValueError):
        extract_record(payload, CVE_ID)


@pytest.mark.parametrize("variant", [0, 16, -5, True, "5", 5.0, None])
def test_build_report_rejects_invalid_variant(variant):
    with pytest.raises(ValueError):
        build_report(None, CVE_ID, variant)


# --- Вибір оцінки ----------------------------------------------------------


def _metric(source: str, metric_type: str, score: float, impact: str) -> dict:
    return {
        "source": source,
        "type": metric_type,
        "cvssData": {
            "version": "3.1",
            "vectorString": f"CVSS:3.1/{source}",
            "baseScore": score,
            "confidentialityImpact": impact,
        },
    }


def test_primary_has_priority_over_preceding_secondary(payload, cve):
    cve["metrics"]["cvssMetricV31"] = [
        _metric("secondary@example.org", "Secondary", 9.9, "HIGH"),
        _metric("primary@example.org", "Primary", 5.0, "HIGH"),
        _metric("primary2@example.org", "Primary", 9.0, "HIGH"),
    ]
    report = analyze(payload)
    assert report["score_source"] == "primary@example.org"
    assert report["score"] == 5.0
    assert report["decision"] == "other"


def test_first_metric_selected_without_primary(payload, cve):
    cve["metrics"]["cvssMetricV31"] = [
        _metric("first@example.org", "Secondary", 8.1, "HIGH"),
        _metric("second@example.org", "Secondary", 3.0, "LOW"),
    ]
    report = analyze(payload)
    assert report["score_source"] == "first@example.org"
    assert report["observed"] == "HIGH"
    assert report["decision"] == "review"


def test_score_and_field_come_from_same_metric(payload, cve):
    # Висока оцінка без ознаки + низька оцінка з ознакою -> не поєднувати.
    cve["metrics"]["cvssMetricV31"] = [
        _metric("primary@example.org", "Primary", 9.5, "LOW"),
        _metric("secondary@example.org", "Secondary", 4.0, "HIGH"),
    ]
    assert analyze(payload)["decision"] == "other"


def test_optional_metric_fields_absent_become_none(payload, cve, primary_data):
    del primary_data["version"]
    del primary_data["vectorString"]
    del cve["metrics"]["cvssMetricV31"][0]["source"]
    report = analyze(payload)
    assert report["cvss_version"] is None
    assert report["vector"] is None
    assert report["score_source"] is None
    assert report["decision"] == "review"


# --- Опис ------------------------------------------------------------------


def test_description_skips_empty_english(payload, cve):
    cve["descriptions"] = [
        {"lang": "en", "value": "   "},
        {"lang": "uk", "value": "Опис"},
        {"lang": "en", "value": "Second English."},
    ]
    assert analyze(payload)["description"] == "Second English."


@pytest.mark.parametrize("descriptions", [[], [{"lang": "uk", "value": "Опис"}]])
def test_description_none_without_english(payload, cve, descriptions):
    cve["descriptions"] = descriptions
    assert analyze(payload)["description"] is None


def test_description_absent_is_none(payload, cve):
    del cve["descriptions"]
    assert analyze(payload)["description"] is None
