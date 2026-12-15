"""Тести ЛР №5: парсинг, очищення, зведення, NumPy, кореляція та CLI.

Тести працюють лише з локальними рядками та файлами, без мережі.
"""

import json
from pathlib import Path

import pandas as pd
import pytest

from labs.lab05 import main as cli
from labs.lab05.analysis import (
    STATUS_CONSTANT,
    STATUS_INSUFFICIENT,
    STATUS_OK,
    clean_data,
    group_summary,
    numpy_summary,
    pearson,
    run_analysis,
)
from labs.lab05.parsing import PageStructureError, parse_page

DATA_DIR = Path(__file__).resolve().parent.parent / "data" / "variant_05"


def card(record_id="T-1", date="2026-10-19", group="group-1", x="1", y="10"):
    """HTML однієї картки; ``None`` пропускає відповідний елемент."""
    parts = [f'<article class="measurement" data-id="{record_id}">']
    parts.append("<h2>Observation <span>1</span></h2>")
    if date is not None:
        parts.append(f'<time datetime="{date}">Date: {date}</time>')
    for name, value in (("group", group), ("x", x), ("y", y)):
        if value is not None:
            parts.append(f'<span class="{name}"> {value} </span>')
    parts.append("</article>")
    return "".join(parts)


def page(*cards: str) -> str:
    """Сторінка з контейнером і службовим елементом поза ним."""
    return (
        "<html><body><p>Службовий текст</p>"
        '<aside><span class="y">999999</span></aside>'
        f'<main id="measurements">{"".join(cards)}</main></body></html>'
    )


def raw_table(*rows: dict) -> pd.DataFrame:
    """Первинна таблиця з рядків-словників (лише поля, що відрізняються)."""
    base = {
        "source_file": "page_1.html",
        "observed_at": "2026-10-19",
        "group": "group-1",
    }
    records = []
    for i, row in enumerate(rows, start=1):
        records.append({**base, "card_index": i, "record_id": f"T-{i}", **row})
    return pd.DataFrame(records)


# --- Розбір HTML ------------------------------------------------------------


def test_parse_page_keeps_card_and_skips_outside_element():
    records = parse_page(page(card(x="0", y="12,5")), "page_1.html")
    assert records == [
        {
            "source_file": "page_1.html",
            "card_index": 1,
            "record_id": "T-1",
            "observed_at": "2026-10-19",
            "group": "group-1",
            "x": "0",
            "y": "12,5",
        }
    ]
    assert all(r["y"] != "999999" for r in records)


def test_parse_page_missing_element_gives_empty_string():
    records = parse_page(page(card(y=None), card(record_id="T-2", date=None)), "p.html")
    assert records[0]["y"] == ""
    assert records[1]["observed_at"] == ""
    assert [r["card_index"] for r in records] == [1, 2]


@pytest.mark.parametrize(
    "html",
    [
        "<html><body><article class='measurement'></article></body></html>",
        '<html><body><main id="measurements"><p>empty</p></main></body></html>',
    ],
)
def test_parse_page_structure_error(html):
    with pytest.raises(PageStructureError):
        parse_page(html, "page_1.html")


# --- Очищення -------------------------------------------------------------


def test_clean_decimal_comma_missing_y_and_bad_y():
    raw = raw_table(
        {"x": "1,5", "y": " 2,50 "},
        {"x": "2", "y": "—"},
        {"x": "3", "y": ""},
        {"x": "4", "y": "abc"},
    )
    clean, rejected, quality = clean_data(raw)

    assert list(clean["record_id"]) == ["T-1", "T-2", "T-3"]
    assert clean.loc[0, "x"] == pytest.approx(1.5)
    assert clean.loc[0, "y"] == pytest.approx(2.5)
    assert clean["y"].isna().tolist() == [False, True, True]
    assert pd.api.types.is_float_dtype(clean["y"])
    assert pd.api.types.is_datetime64_any_dtype(clean["observed_at"])

    assert list(rejected["record_id"]) == ["T-4"]
    assert rejected.loc[0, "y"] == "abc"
    assert rejected.loc[0, "reason"]
    assert quality == {
        "raw_count": 4,
        "rejected_count": 1,
        "duplicate_count": 0,
        "clean_count": 3,
        "missing_y_count": 2,
    }


@pytest.mark.parametrize(
    "row",
    [
        {"record_id": "  "},
        {"observed_at": "2026-02-30"},
        {"observed_at": "2026-1-05"},
        {"observed_at": ""},
        {"group": "group-5"},
        {"x": ""},
        {"x": "-1"},
        {"x": "nan"},
        {"x": "inf"},
        {"y": "-0,5"},
    ],
)
def test_clean_rejects_invalid_rows(row):
    clean, rejected, quality = clean_data(raw_table({"x": "1", "y": "1", **row}))
    assert clean.empty
    assert quality["rejected_count"] == 1
    assert rejected.loc[0, "reason"] != ""


def test_zero_is_known_value():
    clean, _, quality = clean_data(raw_table({"x": "0", "y": "0"}))
    assert clean.loc[0, "y"] == 0
    assert quality["missing_y_count"] == 0


def test_duplicates_keep_first_valid_occurrence():
    raw = pd.DataFrame(
        [
            {"source_file": "page_1.html", "card_index": 1, "record_id": "D-1",
             "observed_at": "2026-10-19", "group": "group-1", "x": "1", "y": "bad"},
            {"source_file": "page_1.html", "card_index": 2, "record_id": "D-1",
             "observed_at": "2026-10-19", "group": "group-1", "x": "2", "y": "20"},
            {"source_file": "page_2.html", "card_index": 1, "record_id": "D-1",
             "observed_at": "2026-10-19", "group": "group-1", "x": "3", "y": "30"},
        ]
    )  # fmt: skip
    clean, _, quality = clean_data(raw)

    assert len(clean) == 1
    assert clean.loc[0, "x"] == 2
    assert (clean.loc[0, "source_file"], clean.loc[0, "card_index"]) == (
        "page_1.html",
        2,
    )
    assert quality["rejected_count"] == 1
    assert quality["duplicate_count"] == 1
    assert quality["raw_count"] == (
        quality["rejected_count"] + quality["duplicate_count"] + quality["clean_count"]
    )


# --- Контрольний приклад 6.2 ------------------------------------------------


def test_control_example():
    raw = raw_table({"x": "1", "y": "10"}, {"x": "2", "y": ""}, {"x": "3", "y": "30"})
    result = run_analysis(raw, threshold=30, variant=1)

    row = result.group_summary.iloc[0]
    assert row["group"] == "group-1"
    assert (row["rows"], row["known_y"], row["missing_y"]) == (3, 2, 1)
    assert row["mean_y"] == pytest.approx(20)
    assert row["median_y"] == pytest.approx(20)
    assert row["above_count"] == 1

    assert result.summary == {
        "variant": 1,
        "threshold": 30,
        "quality": {
            "raw_count": 3,
            "rejected_count": 0,
            "duplicate_count": 0,
            "clean_count": 3,
            "missing_y_count": 1,
        },
        "numpy_summary": {"mean_y": pytest.approx(20.0), "std_y": pytest.approx(10.0)},
        "correlation": {
            "overall": {"pairs": 2, "r": None, "status": STATUS_INSUFFICIENT},
            "by_group": {
                "group-1": {"pairs": 2, "r": None, "status": STATUS_INSUFFICIENT}
            },
        },
    }


def test_group_without_known_y_and_sorting():
    raw = raw_table(
        {"group": "group-2", "x": "1", "y": "—"},
        {"group": "group-1", "x": "1", "y": "5"},
    )
    clean, _, _ = clean_data(raw)
    table = group_summary(clean, threshold=1)
    assert list(table["group"]) == ["group-1", "group-2"]
    empty = table.iloc[1]
    assert pd.isna(empty["mean_y"]) and pd.isna(empty["median_y"])
    assert empty["above_count"] == 0


def test_numpy_summary_all_missing_is_none():
    assert numpy_summary(pd.Series([float("nan")] * 3)) == {
        "mean_y": None,
        "std_y": None,
    }


# --- Кореляція --------------------------------------------------------------


def test_pearson_negative_one():
    result = pearson(pd.Series([1.0, 2.0, 3.0]), pd.Series([3.0, 2.0, 1.0]))
    assert result["status"] == STATUS_OK
    assert result["pairs"] == 3
    assert result["r"] == pytest.approx(-1.0)


def test_pearson_constant_input():
    result = pearson(pd.Series([100.0] * 4), pd.Series([1.0, 2.0, 3.0, 4.0]))
    assert result == {"pairs": 4, "r": None, "status": STATUS_CONSTANT}


def test_pearson_uses_complete_pairs_only():
    x = pd.Series([1.0, 2.0, None, 4.0, 5.0])
    y = pd.Series([2.0, None, 9.0, 8.0, 10.0])
    result = pearson(x, y)
    assert result["pairs"] == 3
    # Повні пари (1, 2), (4, 8), (5, 10) лежать на прямій y = 2x.
    assert result["r"] == pytest.approx(1.0)


# --- CLI: повний запуск і помилки ----------------------------------------------


def test_full_run_on_variant_data(tmp_path, capsys):
    out = tmp_path / "run"
    assert cli.main(["--input-dir", str(DATA_DIR), "--output-dir", str(out)]) == 0
    assert sorted(p.name for p in out.iterdir()) == sorted(cli.OUTPUT_FILES)

    summary = json.loads((out / "summary.json").read_text(encoding="utf-8"))
    assert summary["variant"] == 5
    assert summary["threshold"] == 50
    assert summary["quality"] == {
        "raw_count": 40,
        "rejected_count": 4,
        "duplicate_count": 2,
        "clean_count": 34,
        "missing_y_count": 2,
    }
    assert summary["correlation"]["overall"]["pairs"] == 32
    assert summary["correlation"]["by_group"]["group-4"]["status"] == STATUS_CONSTANT

    table = pd.read_csv(out / "group_summary.csv")
    assert table["rows"].tolist() == [9, 9, 8, 8]
    assert table["known_y"].tolist() == [8, 8, 8, 8]

    rejected = pd.read_csv(out / "rejected.csv", keep_default_na=False)
    assert len(rejected) == 4 and (rejected["reason"] != "").all()
    assert "Готово" in capsys.readouterr().out


def test_refuses_non_empty_output_dir(tmp_path):
    out = tmp_path / "run"
    out.mkdir()
    (out / "old.txt").write_text("keep", encoding="utf-8")
    assert cli.main(["--input-dir", str(DATA_DIR), "--output-dir", str(out)]) == 1
    assert [p.name for p in out.iterdir()] == ["old.txt"]


def test_missing_file(tmp_path, capsys):
    (tmp_path / "page_1.html").write_text(page(card()), encoding="utf-8")
    out = tmp_path / "out"
    assert cli.main(["--input-dir", str(tmp_path), "--output-dir", str(out)]) == 1
    assert "page_2.html" in capsys.readouterr().err
    assert not out.exists()


def test_invalid_utf8(tmp_path):
    (tmp_path / "page_1.html").write_bytes(b"\xff\xfe\xfa broken")
    (tmp_path / "page_2.html").write_text(page(card()), encoding="utf-8")
    assert (
        cli.main(["--input-dir", str(tmp_path), "--output-dir", str(tmp_path / "o")])
        == 1
    )


def test_bad_structure(tmp_path, capsys):
    (tmp_path / "page_1.html").write_text(
        "<html><body>none</body></html>", encoding="utf-8"
    )
    (tmp_path / "page_2.html").write_text(page(card()), encoding="utf-8")
    assert (
        cli.main(["--input-dir", str(tmp_path), "--output-dir", str(tmp_path / "o")])
        == 1
    )
    assert "структура" in capsys.readouterr().err


def test_no_valid_rows(tmp_path):
    bad = page(card(x="-5"))
    (tmp_path / "page_1.html").write_text(bad, encoding="utf-8")
    (tmp_path / "page_2.html").write_text(bad, encoding="utf-8")
    out = tmp_path / "o"
    assert cli.main(["--input-dir", str(tmp_path), "--output-dir", str(out)]) == 1
    assert not out.exists()


def test_all_y_missing_writes_nulls(tmp_path):
    html = page(card(record_id="A", y="—"), card(record_id="B", y=""))
    (tmp_path / "page_1.html").write_text(html, encoding="utf-8")
    (tmp_path / "page_2.html").write_text(
        page(card(record_id="C", y=None)), encoding="utf-8"
    )
    out = tmp_path / "o"
    assert cli.main(["--input-dir", str(tmp_path), "--output-dir", str(out)]) == 0
    summary = json.loads((out / "summary.json").read_text(encoding="utf-8"))
    assert summary["numpy_summary"] == {"mean_y": None, "std_y": None}
    assert summary["correlation"]["overall"]["status"] == STATUS_INSUFFICIENT
