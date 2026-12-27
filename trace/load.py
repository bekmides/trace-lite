"""Чтение CSV с переводами."""

from __future__ import annotations

from typing import IO

import pandas as pd

from trace.models import LoadResult, Msg


def load_csv(source: str | IO) -> LoadResult:
    """Читает CSV из пути или загруженного файла.

    Заглушка: проверки колонок, сумм, дат и дублей появятся позже.
    """
    try:
        df = pd.read_csv(source, parse_dates=["timestamp"])
    except (OSError, ValueError):
        return LoadResult(df=None, errors=[Msg("error.file_unreadable")])
    return LoadResult(df=df)
