"""Клієнт NVD CVE API 2.0: заголовки та один GET-запит.

Модуль не виконує жодних дій під час імпорту. Ключ доступу читається
зі змінної середовища лише в момент виклику ``build_headers()``.
"""

import os

import requests

API_URL = "https://services.nvd.nist.gov/rest/json/cves/2.0"
TIMEOUT = (3.05, 10)  # (з'єднання, очікування читання), секунди
API_KEY_ENV = "NVD_API_KEY"


class UnexpectedStatusError(Exception):
    """Сервер повернув статус, відмінний від 200, без HTTP-помилки (напр. 3xx)."""

    def __init__(self, status_code: int) -> None:
        super().__init__(f"неочікуваний HTTP-статус {status_code}")
        self.status_code = status_code


def build_headers() -> dict[str, str]:
    """Повертає заголовки запиту; ``apiKey`` додається лише за непорожнього ключа."""
    headers = {"Accept": "application/json"}
    api_key = (os.getenv(API_KEY_ENV) or "").strip()
    if api_key:
        headers["apiKey"] = api_key
    return headers


def fetch_response(cve_id: str) -> object:
    """Виконує один GET-запит до NVD і повертає декодоване JSON-тіло.

    Винятки Requests (``Timeout``, ``ConnectionError``, ``HTTPError``,
    ``JSONDecodeError``) не перехоплюються: їх обробляє CLI.
    Для статусу, відмінного від 200, без HTTP-помилки піднімається
    ``UnexpectedStatusError``. Структура даних тут не перевіряється.
    """
    response = requests.get(
        API_URL,
        params={"cveId": cve_id},
        headers=build_headers(),
        timeout=TIMEOUT,
        allow_redirects=False,
    )
    response.raise_for_status()
    if response.status_code != 200:
        raise UnexpectedStatusError(response.status_code)
    return response.json()
