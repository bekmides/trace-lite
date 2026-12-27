"""Отчёты по делу для скачивания."""

from __future__ import annotations

from html import escape

from trace.i18n import msg, t
from trace.models import Analysis, Case


def case_csv(analysis: Analysis, case: Case, lang: str) -> bytes:
    """Возвращает операции дела в CSV (utf-8-sig, чтобы Excel открыл кириллицу).

    Заглушка: строки как в исходном файле, lang пока не используется.
    """
    rows = analysis.df[analysis.df["transaction_id"].isin(case.tx_ids)]
    return rows.sort_values("timestamp").to_csv(index=False).encode("utf-8-sig")


def case_html(analysis: Analysis, case: Case, note: str, lang: str) -> bytes:
    """Возвращает отчёт по делу в HTML.

    Заглушка: только название схемы, причины и заметка аналитика.
    """
    title = escape(t(f"scheme.{case.scheme}", lang))
    reasons = "".join(f"<li>{escape(msg(reason, lang))}</li>" for reason in case.reasons)
    page = (
        f'<!DOCTYPE html><html lang="{escape(lang)}"><head><meta charset="utf-8">'
        f"<title>{title}</title></head><body><h1>{title}</h1>"
        f"<ul>{reasons}</ul><p>{escape(note)}</p></body></html>"
    )
    return page.encode("utf-8")
