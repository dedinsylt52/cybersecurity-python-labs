# ЛР №4. Перегляд запису NVD і правило варіанта (варіант 5)

Консольна утиліта шукає запис у NVD CVE API 2.0 за ідентифікатором CVE,
перевіряє структуру відповіді, вибирає оцінку CVSS v3.1, застосовує правило
варіанта та друкує JSON-звіт. Тести перевіряють програму без звернень до NVD.

## Правило варіанта 5

| Параметр  | Значення                                   |
|-----------|--------------------------------------------|
| Напрям    | Високий вплив на конфіденційність          |
| Поріг `T` | **7.0**                                    |
| Поле      | `cvssData.confidentialityImpact`           |
| Значення  | `HIGH`                                     |

`decision = "review"`, якщо `score >= 7.0` **і** `confidentialityImpact == "HIGH"`
у тій самій вибраній оцінці; інакше `other`.

`confidentialityImpact` (C) — метрика впливу CVSS v3.1: наскільки успішна атака
розкриває конфіденційні дані (`NONE` / `LOW` / `HIGH`). `HIGH` означає повну
втрату конфіденційності або доступ до критичних даних.

Номер варіанта береться з `shared.student.VARIANT_NUMBER` (зараз `5`).

## Структура

```
labs/lab04/
├── main.py            # argparse, load_response(), main(), повідомлення про помилки
├── api_client.py      # build_headers(), fetch_response(): один GET-запит до NVD
├── analysis.py        # extract_record(), build_report(): перевірка даних і правило
├── data/
│   └── nvd_sample.json  # синтетичний запис CVE-2099-10001 (у Git)
└── tests/
    ├── conftest.py      # заборона мережі Requests, очищення NVD_API_KEY, фікстури
    ├── test_analysis.py # правило, межа порога, стани, вибір оцінки, помилки даних
    ├── test_api_client.py # заголовки, параметри, таймаут, HTTP/мережеві помилки
    └── test_main.py     # CLI: локальний режим, коди завершення, stdout/stderr
```

## Встановлення

З кореня репозиторію, в активованому віртуальному середовищі (Python 3.12+):

```
pip install -r requirements.txt
```

## Запуск

Локальний режим (без мережі):

```
python -m labs.lab04.main --cve CVE-2099-10001 --input labs/lab04/data/nvd_sample.json
```

Запит до NVD (лише поодинокі ручні запити):

```
python -m labs.lab04.main --cve CVE-2021-44228
```

Необов'язковий ключ API передається через змінну середовища і надсилається
в заголовку `apiKey` (не в URL):

```
$env:NVD_API_KEY = "..."      # PowerShell
export NVD_API_KEY="..."      # bash
```

### Коди завершення

| Код | Значення                                                              |
|-----|-----------------------------------------------------------------------|
| 0   | Звіт сформовано (у т.ч. `not_found`, `rejected`, `insufficient_data`) |
| 1   | Помилка мережі, HTTP, читання файла, JSON або структури даних         |
| 2   | Неправильні аргументи, формат `--cve` або номер варіанта              |

## Формат звіту

```json
{
  "cve_id": "CVE-2099-10001",
  "variant": 5,
  "description": "Synthetic vulnerability for offline API testing.",
  "vuln_status": "Analyzed",
  "cvss_version": "3.1",
  "score": 9.8,
  "score_source": "nvd@nist.gov",
  "vector": "CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H",
  "rule": {"threshold": 7.0, "field": "confidentialityImpact", "expected": "HIGH"},
  "observed": "HIGH",
  "decision": "review"
}
```

Стани `decision` у порядку перевірки: `not_found` → `rejected` →
`insufficient_data` → `review` → `other`. Стани `other` та
`insufficient_data` **не означають**, що вразливість безпечна; `review` —
лише відповідність навчальному правилу.

Вибір оцінки: перший елемент `metrics.cvssMetricV31` з `type="Primary"`,
а якщо такого немає — перший елемент списку. Інші версії CVSS не аналізуються.

## Перевірка

```
python -m pytest labs/lab04/tests -q
ruff check labs/lab04
ruff format --check labs/lab04
```

Тест межі (`test_threshold_boundary_with_high_confidentiality`) перевіряє
оцінки 6.9 / 7.0 / 7.1: якщо в правилі замінити `>=` на `>`, падає випадок
`7.0-review`. У тестах змінюється лише `baseScore` у копії синтетичної
відповіді — це перевірка логіки порівняння, а не перерахунок CVSS.

## Результати

- `pytest`: 144 passed; `ruff check` і `ruff format --check`: без зауважень.
- Запит до NVD 2026-12-07 (≈20:05 за Києвом):
  `python -m labs.lab04.main --cve CVE-2021-44228` → `vuln_status: Analyzed`,
  `score: 10.0`, `score_source: nvd@nist.gov`,
  `vector: CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:C/C:H/I:H/A:H`, `observed: HIGH`,
  `decision: review`, код завершення 0. Дані NVD змінюються, тому в
  автоматичних тестах цей результат не закріплено.
