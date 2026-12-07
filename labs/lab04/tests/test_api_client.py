"""Тести HTTP-клієнта: підміняється requests.get, а не fetch_response."""

from unittest.mock import Mock

import pytest
import requests

from labs.lab04 import api_client

URL = "https://services.nvd.nist.gov/rest/json/cves/2.0"
CVE_ID = "CVE-2099-10001"


def make_response(status: int = 200, payload: object = None) -> Mock:
    """Двійник requests.Response з потрібним статусом і тілом."""
    response = Mock(spec=requests.Response)
    response.status_code = status
    response.headers = {"Content-Type": "application/json; charset=utf-8"}
    response.json.return_value = payload
    return response


def patch_get(monkeypatch, **kwargs) -> Mock:
    fake_get = Mock(**kwargs)
    monkeypatch.setattr(api_client.requests, "get", fake_get)
    return fake_get


# --- build_headers ---------------------------------------------------------


def test_headers_without_key():
    assert api_client.build_headers() == {"Accept": "application/json"}


@pytest.mark.parametrize("value", ["", "   ", "\t\n"])
def test_headers_with_blank_key(monkeypatch, value):
    monkeypatch.setenv("NVD_API_KEY", value)
    assert api_client.build_headers() == {"Accept": "application/json"}


def test_headers_with_fake_key_is_stripped(monkeypatch):
    monkeypatch.setenv("NVD_API_KEY", "  fake-key-123  ")
    assert api_client.build_headers() == {
        "Accept": "application/json",
        "apiKey": "fake-key-123",
    }


def test_key_is_read_at_call_time(monkeypatch):
    assert "apiKey" not in api_client.build_headers()
    monkeypatch.setenv("NVD_API_KEY", "later-key")
    assert api_client.build_headers()["apiKey"] == "later-key"


# --- fetch_response --------------------------------------------------------


def test_fetch_uses_expected_request(monkeypatch):
    payload = {"startIndex": 0, "totalResults": 0, "vulnerabilities": []}
    response = make_response(payload=payload)
    fake_get = patch_get(monkeypatch, return_value=response)

    assert api_client.fetch_response(CVE_ID) == payload
    fake_get.assert_called_once_with(
        URL,
        params={"cveId": CVE_ID},
        headers={"Accept": "application/json"},
        timeout=(3.05, 10),
        allow_redirects=False,
    )
    response.raise_for_status.assert_called_once_with()


def test_fetch_sends_key_in_header_not_url(monkeypatch):
    monkeypatch.setenv("NVD_API_KEY", "fake-key-123")
    fake_get = patch_get(monkeypatch, return_value=make_response(payload={}))

    api_client.fetch_response(CVE_ID)
    args, kwargs = fake_get.call_args
    assert args == (URL,)
    assert kwargs["headers"]["apiKey"] == "fake-key-123"
    assert kwargs["params"] == {"cveId": CVE_ID}
    assert "Authorization" not in kwargs["headers"]


@pytest.mark.parametrize(
    "exc",
    [
        requests.exceptions.ConnectTimeout("connect"),
        requests.exceptions.ReadTimeout("read"),
        requests.exceptions.ConnectionError("down"),
    ],
)
def test_fetch_propagates_network_errors(monkeypatch, exc):
    patch_get(monkeypatch, side_effect=exc)
    with pytest.raises(type(exc)):
        api_client.fetch_response(CVE_ID)


@pytest.mark.parametrize("status", [404, 403, 500, 503])
def test_fetch_raises_http_error(monkeypatch, status):
    response = make_response(status=status)
    response.raise_for_status.side_effect = requests.exceptions.HTTPError(
        f"{status} error", response=response
    )
    patch_get(monkeypatch, return_value=response)

    with pytest.raises(requests.exceptions.HTTPError) as exc_info:
        api_client.fetch_response(CVE_ID)
    assert exc_info.value.response.status_code == status
    response.json.assert_not_called()


@pytest.mark.parametrize("status", [204, 301, 302])
def test_fetch_rejects_unexpected_status(monkeypatch, status):
    response = make_response(status=status)
    patch_get(monkeypatch, return_value=response)

    with pytest.raises(api_client.UnexpectedStatusError) as exc_info:
        api_client.fetch_response(CVE_ID)
    assert exc_info.value.status_code == status
    response.json.assert_not_called()


def test_fetch_propagates_invalid_json(monkeypatch):
    response = make_response()
    response.json.side_effect = requests.exceptions.JSONDecodeError(
        "Invalid JSON", "{", 1
    )
    patch_get(monkeypatch, return_value=response)

    with pytest.raises(requests.exceptions.JSONDecodeError):
        api_client.fetch_response(CVE_ID)


def test_real_network_is_blocked():
    # Перевірка самої фікстури isolated_environment.
    with pytest.raises(AttributeError):
        requests.get(URL, timeout=1)
