"""CLI ЛР №4: перегляд запису NVD за ідентифікатором CVE.

Запуск з кореня репозиторію:
    python -m labs.lab04.main --cve CVE-2099-10001 --input labs/lab04/data/nvd_sample.json
    python -m labs.lab04.main --cve CVE-2021-44228

Коди завершення: 0 — звіт сформовано; 1 — помилка отримання, читання чи
перевірки даних; 2 — неправильні аргументи або номер варіанта.
"""

import argparse
import json
import re
import sys
from pathlib import Path

import requests

from labs.lab04 import analysis, api_client
from shared.student import VARIANT_NUMBER

CVE_PATTERN = re.compile(r"CVE-[0-9]{4}-[0-9]{4,}")

EXIT_OK = 0
EXIT_DATA_ERROR = 1
EXIT_USAGE_ERROR = 2


def _error(message: str) -> None:
    """Друкує повідомлення про помилку у stderr."""
    print(f"Помилка: {message}", file=sys.stderr)


def load_response(path: str | Path) -> object:
    """Читає локальну відповідь NVD із UTF-8 JSON-файла.

    Піднімає ``OSError``, ``UnicodeDecodeError`` або ``json.JSONDecodeError``.
    """
    with Path(path).open(encoding="utf-8") as file:
        return json.load(file)


def build_parser() -> argparse.ArgumentParser:
    """Створює парсер аргументів командного рядка."""
    parser = argparse.ArgumentParser(
        prog="python -m labs.lab04.main",
        description="Перегляд запису NVD і застосування правила варіанта.",
    )
    parser.add_argument(
        "--cve", required=True, help="ідентифікатор, напр. CVE-2021-44228"
    )
    parser.add_argument(
        "--input", help="шлях до локальної відповіді NVD (без мережевих запитів)"
    )
    return parser


def _fetch(cve_id: str) -> object | None:
    """Отримує відповідь NVD; у разі помилки друкує її та повертає ``None``."""
    try:
        return api_client.fetch_response(cve_id)
    except requests.exceptions.Timeout:
        _error("перевищено час очікування відповіді NVD.")
    except requests.exceptions.ConnectionError:
        _error("не вдалося з'єднатися з NVD.")
    except requests.exceptions.HTTPError as exc:
        status = exc.response.status_code if exc.response is not None else "невідомий"
        _error(f"NVD повернув HTTP-помилку, статус {status}.")
    except api_client.UnexpectedStatusError as exc:
        _error(f"NVD повернув неочікуваний статус {exc.status_code}, очікувався 200.")
    except requests.exceptions.JSONDecodeError:
        _error("відповідь NVD не є коректним JSON.")
    except requests.exceptions.RequestException:
        _error("не вдалося виконати запит до NVD.")
    return None


def _load(path: str) -> object | None:
    """Читає локальний файл; у разі помилки друкує її та повертає ``None``."""
    try:
        return load_response(path)
    except FileNotFoundError:
        _error(f"файл не знайдено: {path}")
    except UnicodeDecodeError:
        _error(f"файл не є текстом у кодуванні UTF-8: {path}")
    except json.JSONDecodeError as exc:
        _error(f"некоректний JSON у файлі {path} (рядок {exc.lineno}).")
    except OSError as exc:
        _error(f"не вдалося прочитати файл {path}: {exc.strerror}")
    return None


def main(argv: list[str] | None = None) -> int:
    """Точка входу CLI. Повертає код завершення."""
    if not analysis.is_valid_variant(VARIANT_NUMBER):
        _error("VARIANT_NUMBER у shared/student.py має бути цілим числом від 1 до 15.")
        return EXIT_USAGE_ERROR

    args = build_parser().parse_args(argv)
    if not CVE_PATTERN.fullmatch(args.cve):
        _error(
            "ідентифікатор має відповідати шаблону CVE-РРРР-NNNN (напр. CVE-2021-44228)."
        )
        return EXIT_USAGE_ERROR

    payload = _load(args.input) if args.input is not None else _fetch(args.cve)
    if payload is None:
        return EXIT_DATA_ERROR

    try:
        record = analysis.extract_record(payload, args.cve)
        report = analysis.build_report(record, args.cve, VARIANT_NUMBER)
    except ValueError as exc:
        _error(f"некоректні дані NVD: {exc}.")
        return EXIT_DATA_ERROR

    print(json.dumps(report, ensure_ascii=False, indent=2))
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
