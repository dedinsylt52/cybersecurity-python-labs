"""ЛР №5: аргументи командного рядка та послідовність виконання.

Запуск з кореня репозиторію:

    python -m labs.lab05.main --input-dir labs/lab05/data/variant_05 \
        --output-dir labs/lab05/results/run_01
"""

import argparse
import json
import sys
from dataclasses import dataclass
from pathlib import Path

from labs.lab05 import analysis, parsing
from shared.student import VARIANT_NUMBER

EXIT_OK = 0
EXIT_ERROR = 1

OUTPUT_FILES = ("clean.csv", "rejected.csv", "group_summary.csv", "summary.json")


@dataclass(frozen=True)
class VariantConfig:
    """Налаштування індивідуального варіанта."""

    number: int
    domain: str
    x_label: str
    y_label: str
    threshold: float


VARIANTS = {
    5: VariantConfig(
        number=5,
        domain="Ринок праці: вакансія",
        x_label="Потрібний досвід, міс",
        y_label="Пропонована зарплата, тис. грн",
        threshold=50,
    ),
}


def _error(message: str) -> None:
    """Друкує повідомлення про помилку у stderr."""
    print(f"Помилка: {message}", file=sys.stderr)


def build_parser() -> argparse.ArgumentParser:
    """Створює парсер аргументів командного рядка."""
    parser = argparse.ArgumentParser(
        prog="python -m labs.lab05.main",
        description="Розбір двох HTML-сторінок і аналітичний звіт варіанта.",
    )
    parser.add_argument(
        "--input-dir",
        required=True,
        type=Path,
        help="каталог із page_1.html і page_2.html",
    )
    parser.add_argument(
        "--output-dir",
        required=True,
        type=Path,
        help="новий або порожній каталог для результатів",
    )
    return parser


def check_output_dir(path: Path) -> str | None:
    """Повертає текст помилки, якщо каталог результатів використати не можна."""
    if not path.exists():
        return None
    if not path.is_dir():
        return f"шлях результатів існує і не є каталогом: {path}"
    if any(path.iterdir()):
        return f"каталог результатів непорожній, перезапис заборонено: {path}"
    return None


def write_outputs(result: analysis.AnalysisResult, output_dir: Path) -> None:
    """Записує чотири вихідні файли в UTF-8. Піднімає ``OSError``/``ValueError``."""
    # Серіалізуємо JSON заздалегідь: allow_nan=False не пропустить NaN/inf.
    summary_text = json.dumps(
        result.summary, ensure_ascii=False, indent=2, allow_nan=False
    )
    output_dir.mkdir(parents=True, exist_ok=True)
    csv_options = {"index": False, "encoding": "utf-8", "lineterminator": "\n"}
    result.clean.to_csv(output_dir / "clean.csv", date_format="%Y-%m-%d", **csv_options)
    result.rejected.to_csv(output_dir / "rejected.csv", **csv_options)
    result.group_summary.to_csv(output_dir / "group_summary.csv", **csv_options)
    (output_dir / "summary.json").write_text(summary_text + "\n", encoding="utf-8")


def run(input_dir: Path, output_dir: Path) -> int:
    """Читає, аналізує й записує результати. Повертає код завершення."""
    config = VARIANTS.get(VARIANT_NUMBER)
    if config is None:
        _error(f"для варіанта {VARIANT_NUMBER} немає налаштувань.")
        return EXIT_ERROR

    problem = check_output_dir(output_dir)
    if problem:
        _error(problem)
        return EXIT_ERROR

    try:
        raw = parsing.load_raw_table(input_dir)
    except FileNotFoundError as exc:
        _error(f"файл не знайдено: {exc.filename}")
        return EXIT_ERROR
    except UnicodeDecodeError:
        _error(f"вхідний файл у каталозі {input_dir} не є коректним UTF-8.")
        return EXIT_ERROR
    except parsing.PageStructureError as exc:
        _error(f"неправильна структура сторінки: {exc}")
        return EXIT_ERROR
    except OSError as exc:
        _error(f"не вдалося прочитати {exc.filename or input_dir}: {exc.strerror}")
        return EXIT_ERROR

    try:
        result = analysis.run_analysis(raw, config.threshold, config.number)
    except analysis.NoValidRowsError as exc:
        _error(f"{exc} (вхідний каталог: {input_dir}).")
        return EXIT_ERROR
    except analysis.CalculationError as exc:
        _error(f"помилка обчислення: {exc}.")
        return EXIT_ERROR

    try:
        write_outputs(result, output_dir)
    except (OSError, ValueError) as exc:
        detail = getattr(exc, "strerror", None) or str(exc)
        _error(
            f"не вдалося записати результати в {output_dir}: {detail}. Результат неповний."
        )
        return EXIT_ERROR

    quality = result.summary["quality"]
    print(f"Варіант {config.number}: {config.domain}; поріг y >= {config.threshold}.")
    print(
        "Записи: raw={raw_count}, rejected={rejected_count}, "
        "duplicates={duplicate_count}, clean={clean_count}, "
        "missing_y={missing_y_count}".format(**quality)
    )
    print(analysis.build_conclusion(result, config.x_label, config.y_label))
    print(f"Готово: {', '.join(OUTPUT_FILES)} записано в {output_dir}")
    return EXIT_OK


def main(argv: list[str] | None = None) -> int:
    """Точка входу CLI."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):  # кирилиця в консолі Windows
            stream.reconfigure(encoding="utf-8", errors="replace")
    args = build_parser().parse_args(argv)
    return run(args.input_dir, args.output_dir)


if __name__ == "__main__":
    sys.exit(main())
