"""Чтение CSV с переводами."""

from __future__ import annotations

import csv
import re
from io import StringIO
from math import isfinite
from os import PathLike
from pathlib import Path
from typing import IO

import pandas as pd

from trace.models import LoadResult, Msg

Source = str | PathLike[str] | bytes | IO
REQUIRED = (
    "transaction_id", "timestamp", "sender_account", "receiver_account",
    "amount", "channel", "city", "sender_account_age_days",
)


def _read(source: Source) -> str:
    """Читает файл целиком, даже если Streamlit уже сдвинул позицию чтения."""
    if isinstance(source, (str, PathLike)):
        data = Path(source).read_bytes()
    elif isinstance(source, bytes):
        data = source
    elif hasattr(source, "getvalue"):
        data = source.getvalue()
    else:
        data = source.read()
    if isinstance(data, str):
        return data.removeprefix("\ufeff")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1251")


def _header(line: str) -> tuple[str, list[str]]:
    """Выбирает разделитель по заголовку и приводит названия к общему виду."""
    candidates = {}
    for sep in (",", ";"):
        fields = next(csv.reader([line], delimiter=sep, skipinitialspace=True))
        candidates[sep] = [re.sub(r"[\s_]+", "_", name.strip().lower()) for name in fields]
    delimiter = max(candidates, key=lambda sep: len(set(REQUIRED).intersection(candidates[sep])))
    columns = candidates[delimiter]
    if not set(REQUIRED).intersection(columns) and all(len(c) == 1 for c in candidates.values()):
        raise csv.Error("delimiter")
    if any(columns.count(name) > 1 for name in REQUIRED):
        raise csv.Error("duplicate column")
    return delimiter, columns


def _rows(stream: StringIO, delimiter: str, columns: list[str], offset: int) -> pd.DataFrame:
    """Сохраняет номера начальных строк записей с учётом пустых строк и кавычек."""
    reader = csv.reader(stream, delimiter=delimiter, strict=True, skipinitialspace=True)
    records = []
    numbers = []
    start = offset + 1
    for row in reader:
        if len(row) > len(columns):
            raise csv.Error("extra fields")
        if len(row) > 1 or (row and row[0].strip()):
            numbers.append(start)
            records.append([value.strip() for value in row] + [""] * (len(columns) - len(row)))
        start = offset + reader.line_num + 1
    return pd.DataFrame(records, columns=columns, index=numbers)


def _validate(df: pd.DataFrame) -> LoadResult:
    """Пропускает строку один раз и ищет дубли только среди корректных переводов."""
    warnings = []
    df["timestamp"] = pd.to_datetime(df["timestamp"], format="mixed", errors="coerce")
    df["amount"] = pd.to_numeric(df["amount"], errors="coerce")
    df["sender_account_age_days"] = pd.to_numeric(df["sender_account_age_days"], errors="coerce")
    checks = {
        "load_bad_date": df["timestamp"].isna(),
        "load_bad_amount": ~(df["amount"].gt(0) & df["amount"].map(isfinite)),
        "load_empty_account": df["sender_account"].eq("") | df["receiver_account"].eq(""),
    }
    for code, mask in checks.items():
        invalid = df.index[mask.loc[df.index]]
        if len(invalid):
            warnings.append(_warning(code, invalid))
            df = df.drop(invalid)
    duplicates = df.index[df["transaction_id"].duplicated()]
    if len(duplicates):
        warnings.append(_warning("load_duplicate", duplicates))
        df = df.drop(duplicates)
    if df.empty:
        return LoadResult(None, [Msg("load_no_valid_rows")], warnings)
    return LoadResult(df.reset_index(drop=True), warnings=warnings)


def _warning(code: str, numbers: pd.Index) -> Msg:
    """Передаёт общее число пропусков и первые пять номеров для показа."""
    return Msg(code, {"n": len(numbers), "rows": ", ".join(map(str, numbers[:5]))})


def _parse(text: str) -> LoadResult:
    """Проверяет формат и наличие обязательных колонок до разбора переводов."""
    if "\x00" in text:
        raise csv.Error("NUL")
    stream = StringIO(text, newline="")
    for offset, line in enumerate(stream, start=1):
        if line.strip():
            break
    else:
        return LoadResult(None, [Msg("load_empty")])

    delimiter, columns = _header(line)
    missing = [name for name in REQUIRED if name not in columns]
    if missing == ["amount"]:
        return LoadResult(None, [Msg("load_missing_amount")])
    if missing:
        return LoadResult(None, [Msg("load_missing_columns", {"columns": ", ".join(missing)})])
    return _validate(_rows(stream, delimiter, columns, offset))


def load_csv(source: Source) -> LoadResult:
    """Читает переводы из пути, байтов или файла и возвращает сообщения о проблемах."""
    try:
        return _parse(_read(source))
    except (UnicodeError, csv.Error):
        return LoadResult(None, [Msg("load_invalid_csv")])
    except Exception:
        # Внешний файловый объект может выбросить произвольное исключение.
        return LoadResult(None, [Msg("load_unreadable")])
