"""Проверки загрузки переводов и сообщений о проблемах."""

from io import BytesIO, StringIO
from pathlib import Path
from unittest.mock import Mock

import pandas as pd
import pytest

from trace.i18n import LANGS, msg
from trace.load import load_csv
from trace.models import LoadResult, Msg

HEADER = "transaction_id,timestamp,sender_account,receiver_account,amount,channel,city,sender_account_age_days"
ROW = "001,2025-02-10 12:30:00,0003,0004,25,other,Unknown,12"


def _file(*rows: str) -> bytes:
    """Собирает файл с заголовком и указанными строками."""
    return "\n".join((HEADER, *rows)).encode()


def _fatal(result: LoadResult, code: str) -> None:
    """Проверяет остановку анализа и доступность обоих переводов."""
    assert result.df is None
    assert len(result.errors) == 1
    error = result.errors[0]
    assert isinstance(error, Msg) and error.code == code
    for lang in LANGS:
        assert msg(error, lang) != code


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "cp1251"])
@pytest.mark.parametrize("sep", [",", ";"])
def test_formats(encoding: str, sep: str) -> None:
    """Проверяет кодировки, разделители, лишнее поле и неизвестные значения."""
    city = "Town №42"
    header = sep.join(f" {name.upper().replace('_', ' ')} " for name in HEADER.split(","))
    row = ROW.replace("Unknown", city).replace(",", sep)
    result = load_csv(f'{header}{sep}note\r\n{row}{sep}"a,b;c"'.encode(encoding))
    assert not result.errors and not result.warnings
    df = result.df
    assert df is not None
    assert df.loc[0, "timestamp"] == pd.Timestamp("2025-02-10 12:30")
    assert df.loc[0, "amount"] == 25
    assert df.loc[0, "sender_account_age_days"] == 12
    assert df.loc[0, "transaction_id"] == "001"
    assert df.loc[0, "sender_account"] == "0003"
    assert df.loc[0, "receiver_account"] == "0004"
    assert df.loc[0, "channel"] == "other"
    assert df.loc[0, "city"] == city


def test_quoted_header() -> None:
    """Не принимает запятые внутри названия лишней колонки за разделители."""
    header = HEADER.replace("sender_account", "Sender _ Account").replace(",", ";")
    data = f'{header};"a,b,c,d,e,f,g,h,i,j"\n{ROW.replace(",", ";")};x'
    result = load_csv(data.encode())
    assert not result.errors and not result.warnings
    assert result.df is not None and len(result.df) == 1


def test_upload() -> None:
    """Проверяет повторную загрузку из буфера с уже прочитанными байтами."""
    upload = BytesIO(_file(ROW))
    upload.read()
    for source in (upload, StringIO(_file(ROW).decode())):
        result = load_csv(source)
        assert result.df is not None and len(result.df) == 1


def test_read_error(tmp_path: Path) -> None:
    """Перехватывает ошибки пути и произвольные сбои чтения."""
    _fatal(load_csv(str(tmp_path / "missing.csv")), "load_unreadable")
    stream = Mock(spec=["read"])
    stream.read.side_effect = RuntimeError()
    _fatal(load_csv(stream), "load_unreadable")


@pytest.mark.parametrize("data", [b"", b" \r\n ", b"\xef\xbb\xbf"])
def test_empty(data: bytes) -> None:
    """Распознаёт пустой файл, в том числе с меткой кодировки."""
    _fatal(load_csv(data), "load_empty")


@pytest.mark.parametrize("data", [b"plain text", b"PK\x00", b"\x98", _file('"bad'), _file(ROW + ",x")])
def test_invalid_csv(data: bytes) -> None:
    """Отклоняет посторонние данные и повреждённые записи."""
    _fatal(load_csv(data), "load_invalid_csv")


@pytest.mark.parametrize("column", HEADER.split(","))
def test_missing_column(column: str) -> None:
    """Показывает имя каждой недостающей колонки без перевода."""
    names = HEADER.split(",")
    names.remove(column)
    result = load_csv(",".join(names).encode())
    _fatal(result, "load_missing_amount" if column == "amount" else "load_missing_columns")
    for lang in LANGS:
        assert column in msg(result.errors[0], lang)


def test_missing_columns() -> None:
    """Перечисляет сразу все недостающие колонки."""
    result = load_csv(HEADER.replace(",amount,channel", "").encode())
    _fatal(result, "load_missing_columns")
    assert result.errors[0].params == {"columns": "amount, channel"}


@pytest.mark.parametrize(
    "old,new,code",
    [
        ("2025-02-10", "2025-02-30", "load_bad_date"),
        (",25,", ",abc,", "load_bad_amount"),
        (",25,", ",0,", "load_bad_amount"),
        (",25,", ",-1,", "load_bad_amount"),
        (",25,", ",inf,", "load_bad_amount"),
        (",25,", ",,", "load_bad_amount"),
        ("0003", "", "load_empty_account"),
        ("0004", "   ", "load_empty_account"),
    ],
)
def test_skip_invalid(old: str, new: str, code: str) -> None:
    """Оставляет корректную запись с тем же идентификатором после плохой."""
    result = load_csv(_file(ROW.replace(old, new), ROW))
    assert not result.errors and result.df is not None and len(result.df) == 1
    assert result.warnings == [Msg(code, {"n": 1, "rows": "2"})]
    for lang in LANGS:
        assert "2" in msg(result.warnings[0], lang)


def test_duplicate_limit() -> None:
    """Считает все дубли, но показывает только пять номеров исходных строк."""
    first = ROW.replace("Unknown", '"a\nb"')
    result = load_csv(_file(first, "", *([ROW.replace(",25,", ",50,")] * 7)))
    assert not result.errors and result.df is not None
    assert result.df["amount"].tolist() == [25]
    assert result.warnings == [Msg("load_duplicate", {"n": 7, "rows": "5, 6, 7, 8, 9"})]
    for lang in LANGS:
        assert "5, 6, 7, 8, 9" in msg(result.warnings[0], lang)


def test_no_valid_rows() -> None:
    """Останавливает анализ без переводов и сохраняет причины пропусков."""
    _fatal(load_csv(_file()), "load_no_valid_rows")
    result = load_csv(_file(ROW.replace("0003", "").replace(",25,", ",0,"), ROW.replace("0004", "")))
    _fatal(result, "load_no_valid_rows")
    assert result.warnings == [
        Msg("load_bad_amount", {"n": 1, "rows": "2"}),
        Msg("load_empty_account", {"n": 1, "rows": "3"}),
    ]


def test_transactions() -> None:
    """Сверяет число переводов, счета и общую сумму с контрольными значениями."""
    result = load_csv(Path(__file__).resolve().parents[1] / "data" / "transactions.csv")
    assert not result.errors and not result.warnings
    df = result.df
    assert df is not None and len(df) == 1000
    assert len(set(df["sender_account"]) | set(df["receiver_account"])) == 205
    assert df["amount"].sum() == 52_570_190
