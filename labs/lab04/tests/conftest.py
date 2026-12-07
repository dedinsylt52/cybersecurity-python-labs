"""Спільні фікстури тестів ЛР №4."""

import json
from pathlib import Path

import pytest

SAMPLE_PATH = Path(__file__).resolve().parent.parent / "data" / "nvd_sample.json"


@pytest.fixture(autouse=True)
def isolated_environment(monkeypatch):
    """Прибирає успадкований ключ і забороняє справжні запити Requests."""
    monkeypatch.delenv("NVD_API_KEY", raising=False)
    monkeypatch.delattr("requests.sessions.Session.request")


@pytest.fixture
def sample_path() -> Path:
    """Шлях до синтетичної відповіді NVD."""
    return SAMPLE_PATH


@pytest.fixture
def payload() -> dict:
    """Новий словник синтетичної відповіді для кожного тесту."""
    return json.loads(SAMPLE_PATH.read_text(encoding="utf-8"))


@pytest.fixture
def cve(payload) -> dict:
    """Об'єкт cve всередині синтетичної відповіді (для зміни в тесті)."""
    return payload["vulnerabilities"][0]["cve"]


@pytest.fixture
def primary_data(cve) -> dict:
    """cvssData першої (Primary) оцінки v3.1."""
    return cve["metrics"]["cvssMetricV31"][0]["cvssData"]
