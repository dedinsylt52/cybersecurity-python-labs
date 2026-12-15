"""Розбір HTML-сторінок: HTML → первинні записи.

Модуль лише виділяє текст полів кожної картки. Числа тут не перетворюються
й не перевіряються — це робить ``labs.lab05.analysis``.
"""

from pathlib import Path

import pandas as pd
from bs4 import BeautifulSoup

CONTAINER_SELECTOR = "main#measurements"
CARD_SELECTOR = "article.measurement"
PAGE_FILES = ("page_1.html", "page_2.html")

RAW_COLUMNS = (
    "source_file",
    "card_index",
    "record_id",
    "observed_at",
    "group",
    "x",
    "y",
)


class PageStructureError(ValueError):
    """Сторінка не містить очікуваного контейнера або карток."""


def _field_text(card, selector: str) -> str:
    """Текст елемента всередині картки або ``""``, якщо елемента немає."""
    element = card.select_one(selector)
    if element is None:
        return ""
    return element.get_text(" ", strip=True)


def _time_value(card) -> str:
    """Атрибут ``datetime`` елемента ``time`` або ``""``."""
    element = card.select_one("time")
    if element is None:
        return ""
    return str(element.get("datetime", "")).strip()


def parse_page(html: str, source_file: str) -> list[dict]:
    """Перетворює текст HTML на список первинних записів.

    Кожна картка ``article.measurement`` у ``main#measurements`` дає один
    словник; поля збираються в межах однієї картки, тож пропущений елемент
    не зсуває значення сусідніх карток. Елементи поза контейнером ігноруються.

    Піднімає ``PageStructureError``, якщо немає контейнера або карток.
    """
    soup = BeautifulSoup(html, "html.parser")
    container = soup.select_one(CONTAINER_SELECTOR)
    if container is None:
        raise PageStructureError(f"не знайдено контейнер {CONTAINER_SELECTOR}")
    cards = container.select(CARD_SELECTOR)
    if not cards:
        raise PageStructureError(
            f"у контейнері {CONTAINER_SELECTOR} немає карток {CARD_SELECTOR}"
        )

    records = []
    for index, card in enumerate(cards, start=1):
        records.append(
            {
                "source_file": source_file,
                "card_index": index,
                "record_id": str(card.get("data-id", "")).strip(),
                "observed_at": _time_value(card),
                "group": _field_text(card, ".group"),
                "x": _field_text(card, ".x"),
                "y": _field_text(card, ".y"),
            }
        )
    return records


def read_html(path: Path) -> str:
    """Читає HTML-файл у строгому UTF-8.

    Піднімає ``FileNotFoundError``, ``UnicodeDecodeError`` або ``OSError``.
    """
    return path.read_text(encoding="utf-8", errors="strict")


def load_raw_table(input_dir: Path) -> pd.DataFrame:
    """Читає ``page_1.html`` і ``page_2.html`` та повертає первинну таблицю.

    Порядок рядків: картки ``page_1.html``, потім ``page_2.html``.
    Піднімає ``PageStructureError`` з назвою файла в повідомленні.
    """
    records: list[dict] = []
    for name in PAGE_FILES:
        path = input_dir / name
        html = read_html(path)
        try:
            records.extend(parse_page(html, name))
        except PageStructureError as exc:
            raise PageStructureError(f"{path}: {exc}") from exc
    return pd.DataFrame(records, columns=list(RAW_COLUMNS))
