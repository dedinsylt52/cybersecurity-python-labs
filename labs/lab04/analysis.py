"""Перевірка відповіді NVD і застосування правила варіанта.

Функції модуля працюють лише з переданими аргументами: не читають файлів
і змінних середовища, не виконують HTTP-запитів, нічого не друкують і не
змінюють отриманий ``payload``. Порушення контракту — ``NvdDataError``
(підклас ``ValueError``).
"""

import math

REJECTED_STATUS = "Rejected"


class NvdDataError(ValueError):
    """Відповідь NVD порушує очікуваний контракт (структура, тип, значення)."""


# Допустимі значення полів cvssData (CVSS v3.1), розділ 2.2.
ALLOWED_VALUES: dict[str, frozenset[str]] = {
    "attackVector": frozenset({"NETWORK", "ADJACENT_NETWORK", "LOCAL", "PHYSICAL"}),
    "attackComplexity": frozenset({"LOW", "HIGH"}),
    "privilegesRequired": frozenset({"NONE", "LOW", "HIGH"}),
    "userInteraction": frozenset({"NONE", "REQUIRED"}),
    "scope": frozenset({"UNCHANGED", "CHANGED"}),
    "confidentialityImpact": frozenset({"NONE", "LOW", "HIGH"}),
    "integrityImpact": frozenset({"NONE", "LOW", "HIGH"}),
    "availabilityImpact": frozenset({"NONE", "LOW", "HIGH"}),
}

# Правила варіантів: (поріг T, поле, очікуване значення).
VARIANT_RULES: dict[int, tuple[float, str, str]] = {
    1: (7.0, "attackVector", "NETWORK"),
    2: (8.0, "attackComplexity", "LOW"),
    3: (7.0, "privilegesRequired", "NONE"),
    4: (8.0, "userInteraction", "NONE"),
    5: (7.0, "confidentialityImpact", "HIGH"),
    6: (7.0, "integrityImpact", "HIGH"),
    7: (7.0, "availabilityImpact", "HIGH"),
    8: (9.0, "scope", "CHANGED"),
    9: (5.0, "attackVector", "LOCAL"),
    10: (6.0, "privilegesRequired", "LOW"),
    11: (6.0, "userInteraction", "REQUIRED"),
    12: (6.0, "confidentialityImpact", "LOW"),
    13: (6.0, "integrityImpact", "LOW"),
    14: (6.0, "availabilityImpact", "LOW"),
    15: (8.0, "attackComplexity", "HIGH"),
}


def is_valid_variant(variant: object) -> bool:
    """Чи є ``variant`` цілим числом 1–15 (``bool`` не приймається)."""
    return (
        isinstance(variant, int)
        and not isinstance(variant, bool)
        and variant in VARIANT_RULES
    )


def _optional_str(container: dict, key: str, where: str) -> str | None:
    """Повертає ``None`` за відсутності ключа або непорожній рядок."""
    if key not in container:
        return None
    value = container[key]
    if not isinstance(value, str) or not value.strip():
        raise NvdDataError(f"{where}.{key} має бути непорожнім рядком")
    return value


def _validate_score(value: object) -> float:
    """Перевіряє baseScore: скінченне число 0–10, не bool і не рядок."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise NvdDataError("cvssData.baseScore має бути числом")
    if not math.isfinite(value) or not 0 <= value <= 10:
        raise NvdDataError("cvssData.baseScore має бути скінченним числом від 0 до 10")
    return float(value)


def _select_description(cve: dict) -> str | None:
    """Перший непорожній англійський опис або ``None``."""
    if "descriptions" not in cve:
        return None
    descriptions = cve["descriptions"]
    if not isinstance(descriptions, list):
        raise NvdDataError("cve.descriptions має бути списком")
    for item in descriptions:
        if not (
            isinstance(item, dict)
            and isinstance(item.get("lang"), str)
            and isinstance(item.get("value"), str)
        ):
            raise NvdDataError(
                "елементи cve.descriptions мають бути об'єктами з рядками lang і value"
            )
    for item in descriptions:
        if item["lang"] == "en" and item["value"].strip():
            return item["value"]
    return None


def _select_metric(cve: dict) -> dict | None:
    """Вибирає оцінку CVSS v3.1 і перевіряє її спільні поля.

    Повертає ``None``, якщо оцінки v3.1 немає (брак даних).
    """
    if "metrics" not in cve:
        return None
    metrics = cve["metrics"]
    if not isinstance(metrics, dict):
        raise NvdDataError("cve.metrics має бути об'єктом")
    if "cvssMetricV31" not in metrics:
        return None
    entries = metrics["cvssMetricV31"]
    if not isinstance(entries, list):
        raise NvdDataError("metrics.cvssMetricV31 має бути списком")
    if not entries:
        return None
    if not all(isinstance(entry, dict) for entry in entries):
        raise NvdDataError("елементи metrics.cvssMetricV31 мають бути об'єктами")

    selected = next(
        (entry for entry in entries if entry.get("type") == "Primary"), entries[0]
    )

    cvss_data = selected.get("cvssData")
    if not isinstance(cvss_data, dict):
        raise NvdDataError("cvssData вибраної оцінки має бути об'єктом")
    if "baseScore" not in cvss_data:
        raise NvdDataError("у cvssData вибраної оцінки немає baseScore")
    score = _validate_score(cvss_data["baseScore"])

    version = _optional_str(cvss_data, "version", "cvssData")
    if version is not None and version != "3.1":
        raise NvdDataError(f"cvssData.version має бути '3.1', отримано {version!r}")

    return {
        "score": score,
        "source": _optional_str(selected, "source", "cvssMetricV31[]"),
        "version": version,
        "vector": _optional_str(cvss_data, "vectorString", "cvssData"),
        "cvss_data": dict(cvss_data),  # копія: payload не змінюється
    }


def extract_record(payload: object, cve_id: str) -> dict | None:
    """Перевіряє відповідь NVD і повертає внутрішній запис або ``None``.

    ``None`` означає, що пошук повернув порожній список (запис не знайдено).

    Формат внутрішнього запису::

        {
            "cve_id": str,              # ідентифікатор із відповіді
            "vuln_status": str | None,  # vulnStatus або None, якщо відсутній
            "description": str | None,  # перший непорожній опис "en"
            "metric": None | {          # вибрана оцінка CVSS v3.1
                "score": float,         # baseScore, 0–10
                "source": str | None,   # source вибраної оцінки
                "version": str | None,  # "3.1" або None
                "vector": str | None,   # vectorString
                "cvss_data": dict,      # копія cvssData для правила варіанта
            },
        }

    ``metric`` дорівнює ``None``, якщо оцінки немає, а також для статусу
    ``Rejected`` і за відсутнього статусу (оцінки тоді не аналізуються).
    """
    if not isinstance(payload, dict):
        raise NvdDataError("відповідь має бути JSON-об'єктом")
    if "vulnerabilities" not in payload:
        raise NvdDataError("у відповіді немає поля vulnerabilities")
    vulnerabilities = payload["vulnerabilities"]
    if not isinstance(vulnerabilities, list):
        raise NvdDataError("vulnerabilities має бути списком")
    if not vulnerabilities:
        return None
    if len(vulnerabilities) > 1:
        raise NvdDataError(
            "для точного ідентифікатора очікується не більше одного запису"
        )

    item = vulnerabilities[0]
    if not isinstance(item, dict) or not isinstance(item.get("cve"), dict):
        raise NvdDataError("елемент vulnerabilities має містити об'єкт cve")
    cve = item["cve"]
    if cve.get("id") != cve_id:
        raise NvdDataError("cve.id не збігається із запитаним ідентифікатором")

    status = _optional_str(cve, "vulnStatus", "cve")
    record: dict = {
        "cve_id": cve_id,
        "vuln_status": status,
        "description": _select_description(cve),
        "metric": None,
    }
    if status is None or status == REJECTED_STATUS:
        return record
    record["metric"] = _select_metric(cve)
    return record


def build_report(record: dict | None, cve_id: str, variant: int) -> dict:
    """Застосовує правило варіанта до запису і повертає словник звіту.

    Правило: ``score >= T`` і ``cvssData[field] == expected`` у тій самій
    вибраній оцінці. Стани: not_found, rejected, insufficient_data,
    review, other.
    """
    if not is_valid_variant(variant):
        raise NvdDataError("номер варіанта має бути цілим числом від 1 до 15")
    threshold, field, expected = VARIANT_RULES[variant]

    report: dict = {
        "cve_id": cve_id,
        "variant": variant,
        "description": None,
        "vuln_status": None,
        "cvss_version": None,
        "score": None,
        "score_source": None,
        "vector": None,
        "rule": {"threshold": threshold, "field": field, "expected": expected},
        "observed": None,
        "decision": "not_found",
    }
    if record is None:
        return report
    if record.get("cve_id") != cve_id:
        raise NvdDataError("запис належить іншому ідентифікатору CVE")

    report["description"] = record["description"]
    report["vuln_status"] = record["vuln_status"]

    if record["vuln_status"] == REJECTED_STATUS:
        report["decision"] = "rejected"
        return report

    metric = record["metric"]
    if record["vuln_status"] is None or metric is None:
        report["decision"] = "insufficient_data"
        return report

    report["cvss_version"] = metric["version"]
    report["score"] = metric["score"]
    report["score_source"] = metric["source"]
    report["vector"] = metric["vector"]

    cvss_data = metric["cvss_data"]
    if field not in cvss_data:
        report["decision"] = "insufficient_data"
        return report
    observed = cvss_data[field]
    if not isinstance(observed, str) or observed not in ALLOWED_VALUES[field]:
        raise NvdDataError(f"недопустиме значення cvssData.{field}: {observed!r}")

    report["observed"] = observed
    matches = metric["score"] >= threshold and observed == expected
    report["decision"] = "review" if matches else "other"
    return report
