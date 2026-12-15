"""Очищення первинної таблиці, групові зведення, NumPy та кореляція.

Модуль не читає й не записує файли: він отримує ``DataFrame`` і повертає
таблиці та словники, готові до збереження.
"""

import math
import re
from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy import stats

VALID_GROUPS = ("group-1", "group-2", "group-3", "group-4")
# Дозволені позначення пропуску y (після strip()).
MISSING_Y_MARKERS = frozenset({"", "—"})
DATE_PATTERN = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
MIN_PAIRS = 3

RAW_FIELDS = [
    "source_file",
    "card_index",
    "record_id",
    "observed_at",
    "group",
    "x",
    "y",
]
CLEAN_COLUMNS = [
    "record_id",
    "observed_at",
    "group",
    "x",
    "y",
    "source_file",
    "card_index",
]
REJECTED_COLUMNS = [*RAW_FIELDS, "reason"]
SUMMARY_COLUMNS = [
    "group",
    "rows",
    "known_y",
    "missing_y",
    "mean_y",
    "median_y",
    "above_count",
]

STATUS_OK = "ok"
STATUS_INSUFFICIENT = "insufficient_data"
STATUS_CONSTANT = "constant_input"


class CalculationError(ArithmeticError):
    """Обчислення дало NaN або нескінченність там, де очікувалося число."""


class NoValidRowsError(ValueError):
    """Після очищення не залишилося жодного придатного рядка."""


@dataclass
class AnalysisResult:
    """Усе, що потрібно записати після успішного аналізу."""

    clean: pd.DataFrame
    rejected: pd.DataFrame
    group_summary: pd.DataFrame
    summary: dict


# --- Очищення -------------------------------------------------------------


def _text(series: pd.Series) -> pd.Series:
    """Рядки без пробілів на краях; відсутні значення → ``""``."""
    return series.fillna("").astype(str).str.strip()


def to_number(text: pd.Series) -> pd.Series:
    """Перетворює текст на числа: десяткова кома → крапка, помилки → NaN."""
    return pd.to_numeric(
        _text(text).str.replace(",", ".", regex=False), errors="coerce"
    )


def _valid_date(text: str) -> bool:
    """Реальна календарна дата точно у форматі YYYY-MM-DD."""
    if not DATE_PATTERN.fullmatch(text):
        return False
    return not pd.isna(pd.to_datetime(text, format="%Y-%m-%d", errors="coerce"))


def _valid_number(value: float) -> bool:
    """Скінченне невід'ємне число."""
    return bool(np.isfinite(value)) and value >= 0


def clean_data(raw: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    """Застосовує правила очищення розділу 3.3.

    Повертає ``(clean, rejected, quality)``. Рядок із дозволеним пропуском y
    лишається в ``clean`` з NaN у стовпці ``y``.
    """
    raw = raw.reset_index(drop=True)
    record_id = _text(raw["record_id"])
    observed = _text(raw["observed_at"])
    group = _text(raw["group"])
    x_text = _text(raw["x"])
    y_text = _text(raw["y"])

    # Пропуск y фіксуємо за первинним текстом ДО перетворення.
    y_missing = y_text.isin(MISSING_Y_MARKERS)
    x_num = to_number(x_text)
    y_num = to_number(y_text).where(~y_missing)

    reasons = []
    for i in range(len(raw)):
        if not record_id[i]:
            reasons.append("порожній record_id")
        elif not observed[i]:
            reasons.append("відсутня дата observed_at")
        elif not _valid_date(observed[i]):
            reasons.append(f"некоректна дата observed_at: {observed[i]!r}")
        elif group[i] not in VALID_GROUPS:
            reasons.append(f"невідома група: {group[i]!r}")
        elif not x_text[i]:
            reasons.append("відсутнє обов'язкове значення x")
        elif not _valid_number(x_num[i]):
            reasons.append(f"x не є скінченним невід'ємним числом: {x_text[i]!r}")
        elif not y_missing[i] and not _valid_number(y_num[i]):
            reasons.append(f"y не є скінченним невід'ємним числом: {y_text[i]!r}")
        else:
            reasons.append("")
    reason = pd.Series(reasons, index=raw.index, dtype=object)
    valid = reason == ""

    rejected = raw.loc[~valid, RAW_FIELDS].copy()
    rejected["reason"] = reason[~valid]
    rejected = rejected.reset_index(drop=True)[REJECTED_COLUMNS]

    candidates = pd.DataFrame(
        {
            "record_id": record_id,
            "observed_at": pd.to_datetime(observed.where(valid), format="%Y-%m-%d"),
            "group": group,
            "x": x_num.astype(float),
            "y": y_num.astype(float),
            "source_file": raw["source_file"],
            "card_index": raw["card_index"].astype(int),
        }
    )[valid]
    # Порядок рядків уже: картки page_1.html, потім page_2.html.
    clean = candidates.drop_duplicates(subset="record_id", keep="first")
    clean = clean.reset_index(drop=True)[CLEAN_COLUMNS]

    quality = {
        "raw_count": len(raw),
        "rejected_count": len(rejected),
        "duplicate_count": int(len(candidates) - len(clean)),
        "clean_count": len(clean),
        "missing_y_count": int(clean["y"].isna().sum()),
    }
    total = (
        quality["rejected_count"] + quality["duplicate_count"] + quality["clean_count"]
    )
    if quality["raw_count"] != total:
        raise CalculationError(
            "порушено баланс: raw_count != rejected_count + duplicate_count + clean_count"
        )
    return clean, rejected, quality


# --- Зведення та NumPy ------------------------------------------------------


def group_summary(clean: pd.DataFrame, threshold: float) -> pd.DataFrame:
    """Групове зведення y для кожної групи чистої таблиці."""
    if clean.empty:
        return pd.DataFrame(columns=SUMMARY_COLUMNS)
    data = clean.assign(above=clean["y"].ge(threshold))  # NaN >= T → False
    summary = (
        data.groupby("group", sort=True)
        .agg(
            rows=("y", "size"),
            known_y=("y", "count"),
            mean_y=("y", "mean"),
            median_y=("y", "median"),
            above_count=("above", "sum"),
        )
        .reset_index()
    )
    summary["missing_y"] = summary["rows"] - summary["known_y"]
    for column in ("rows", "known_y", "missing_y", "above_count"):
        summary[column] = summary[column].astype(int)
    return summary.sort_values("group").reset_index(drop=True)[SUMMARY_COLUMNS]


def numpy_summary(y: pd.Series) -> dict:
    """Середнє та стандартне відхилення (ddof=0) відомих y через NumPy.

    Якщо відомих y немає, обидва значення ``None``.
    Піднімає ``CalculationError``, якщо результат не скінченний.
    """
    values = y.dropna().to_numpy(dtype=float)
    if values.size == 0:
        return {"mean_y": None, "std_y": None}
    if not np.all(np.isfinite(values)):
        raise CalculationError("масив y містить нескінченні значення")
    mean = float(np.mean(values))
    std = float(np.std(values, ddof=0))
    if not (math.isfinite(mean) and math.isfinite(std)):
        raise CalculationError("середнє або стандартне відхилення не є скінченним")
    return {"mean_y": mean, "std_y": std}


# --- Кореляція --------------------------------------------------------------


def pearson(x: pd.Series, y: pd.Series) -> dict:
    """Кореляція Пірсона на повних парах (x, y) з одного рядка.

    Спершу перевіряється кількість пар, потім сталість стовпців.
    """
    mask = x.notna() & y.notna()  # одна маска для обох стовпців
    xs = x[mask].to_numpy(dtype=float)
    ys = y[mask].to_numpy(dtype=float)
    pairs = int(mask.sum())
    if pairs < MIN_PAIRS:
        return {"pairs": pairs, "r": None, "status": STATUS_INSUFFICIENT}
    if np.ptp(xs) == 0 or np.ptp(ys) == 0:
        return {"pairs": pairs, "r": None, "status": STATUS_CONSTANT}
    r = float(stats.pearsonr(xs, ys).statistic)
    if not math.isfinite(r):
        raise CalculationError(f"pearsonr повернув нескінченне значення ({pairs} пар)")
    return {"pairs": pairs, "r": r, "status": STATUS_OK}


def correlations(clean: pd.DataFrame) -> dict:
    """Кореляція для всього набору та окремо для кожної групи."""
    by_group = {
        str(name): pearson(part["x"], part["y"])
        for name, part in clean.groupby("group", sort=True)
    }
    return {"overall": pearson(clean["x"], clean["y"]), "by_group": by_group}


# --- Збирання результату ------------------------------------------------------


def run_analysis(raw: pd.DataFrame, threshold: float, variant: int) -> AnalysisResult:
    """Повний аналіз первинної таблиці без запису файлів.

    Піднімає ``NoValidRowsError`` або ``CalculationError``.
    """
    clean, rejected, quality = clean_data(raw)
    if clean.empty:
        raise NoValidRowsError("після очищення не залишилося придатних рядків")
    summary = {
        "variant": int(variant),
        "threshold": threshold,
        "quality": quality,
        "numpy_summary": numpy_summary(clean["y"]),
        "correlation": correlations(clean),
    }
    return AnalysisResult(
        clean=clean,
        rejected=rejected,
        group_summary=group_summary(clean, threshold),
        summary=summary,
    )


def build_conclusion(result: AnalysisResult, x_label: str, y_label: str) -> str:
    """Короткий текстовий висновок за відбором і кореляцією."""
    summary = result.summary
    threshold = summary["threshold"]
    table = result.group_summary
    lines = []
    best = int(table["above_count"].max()) if not table.empty else 0
    if best > 0:
        leaders = ", ".join(table.loc[table["above_count"] == best, "group"])
        lines.append(
            f"Найбільше записів із y >= {threshold} ({y_label}): {leaders} — по {best}."
        )
    else:
        lines.append(f"Жоден запис не досяг порога y >= {threshold}.")

    overall = summary["correlation"]["overall"]
    if overall["status"] == STATUS_OK:
        lines.append(
            f"Загальний r Пірсона між «{x_label}» і «{y_label}» = {overall['r']:.4f} "
            f"({overall['pairs']} повних пар)."
        )
    else:
        lines.append(f"Загальна кореляція: {overall['status']}.")
    for name, item in summary["correlation"]["by_group"].items():
        value = "null" if item["r"] is None else f"{item['r']:.4f}"
        lines.append(
            f"  {name}: pairs={item['pairs']}, r={value}, status={item['status']}"
        )
    lines.append("Кореляція описує лише лінійний зв'язок і не доводить причинності.")
    return "\n".join(lines)
