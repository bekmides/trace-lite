"""Отчёт по делу для печати и выгрузка операций счёта. Баллы только из analysis."""

from __future__ import annotations

from datetime import datetime
from html import escape
from typing import Any

import pandas as pd

from trace.graph import case_figure
from trace.i18n import catalog, city, money, msg, t
from trace.models import Analysis, Case, Msg

# С этих знаков Excel начинает формулу, в том числе после табуляции и переноса строки.
_FORMULA = ("=", "+", "-", "@", "\t", "\r", "\n")
_TITLE_SPACE = 90  # Место под заголовок в case_figure: в отчёте заголовок свой.
_WIDE = 2.2  # Маршрут настолько шире своей высоты читается только на альбомном листе.
_TALL = 1.5  # Маршрут настолько выше своей ширины читается только на отдельном листе.
# Ориентация A4 и наибольшие ширина и высота графа в пикселях при полях 10 мм.
# Высота подобрана так, чтобы обычное дело вместе с таблицами заняло один лист.
_SHEETS = {
    "usual": ("portrait", 710, 480),
    "wide": ("landscape", 1040, 170),
    "tall": ("portrait", 710, 940),
}

_STYLE = """
@page { size: A4 %s; margin: 10mm; }
* { box-sizing: border-box; }
body { max-width: %dpx; margin: 0 auto; padding: 0; color: #192736; background: #fff;
  font: 12px/1.3 Arial, sans-serif; print-color-adjust: exact; -webkit-print-color-adjust: exact; }
h1 { margin: 0; font-size: 20px; }
h2 { margin: 9px 0 3px; font-size: 14px; break-after: avoid; }
p, ul { margin: 0; }
ul { padding-left: 18px; }
header { border-bottom: 2px solid #20589F; padding-bottom: 6px; }
.muted { color: #4B5B6B; }
.facts { margin-top: 8px; font-size: 15px; font-weight: bold; }
.columns { display: grid; grid-template-columns: 1fr 1fr; gap: 0 24px; }
.graph { margin: 4px auto 0; overflow: hidden; break-inside: avoid; }
.own-sheet { break-before: page; }
.graph > div { transform-origin: 0 0; }
.note { white-space: pre-wrap; overflow-wrap: anywhere; }
table { width: 100%%; border-collapse: collapse; }
th, td { padding: 1px 6px; border: 1px solid #C3D0DF; text-align: left; overflow-wrap: anywhere; }
th { background: #EAF2FC; }
tr { break-inside: avoid; }
footer { margin-top: 8px; padding-top: 4px; border-top: 1px solid #C3D0DF; font-weight: bold; }
"""


def _scored(analysis: Analysis, rows: pd.DataFrame) -> pd.DataFrame:
    """Присоединяет к операциям готовые баллы, уровни и причины, сохраняя порядок."""
    columns = ["transaction_id", "risk_score", "level", "reasons"]
    return rows.merge(analysis.tx_scores[columns], on="transaction_id", how="left")


def _channel(code: Any, lang: str) -> str:
    """Переводит известные каналы, прочие оставляет как в файле."""
    key = f"channel.{code}"
    return t(key, lang) if key in catalog(lang) else str(code)


def _reasons(messages: list[Msg], lang: str) -> str:
    """Собирает причины операции в одну строку."""
    return " · ".join(msg(item, lang) for item in messages)


def _safe_cell(value: Any) -> Any:
    """Ставит апостроф перед текстом, который Excel принял бы за формулу."""
    if isinstance(value, str) and value.lstrip(" ").startswith(_FORMULA):
        return "'" + value
    return value


def account_csv(analysis: Analysis, account: str, lang: str) -> bytes:
    """Возвращает все операции счёта по времени.

    Разделитель — точка с запятой: его ждёт Excel с русскими и казахскими настройками.
    """
    df = analysis.df
    own = df[(df["sender_account"] == account) | (df["receiver_account"] == account)]
    rows = _scored(analysis, own.sort_values("timestamp", kind="stable"))
    table = pd.DataFrame({
        "tx_id": rows["transaction_id"],
        "datetime": rows["timestamp"].dt.strftime("%Y-%m-%d %H:%M:%S"),
        "sender": rows["sender_account"],
        "receiver": rows["receiver_account"],
        "amount": [money(value, lang) for value in rows["amount"]],
        "channel": [_channel(code, lang) for code in rows["channel"]],
        "city": [city(name, lang) for name in rows["city"]],
        "score": rows["risk_score"],
        "level": [t(f"level.{code}", lang) for code in rows["level"]],
        "reasons": [_reasons(items, lang) for items in rows["reasons"]],
    })
    table = table.apply(lambda column: column.map(_safe_cell))
    table.columns = [t(f"col.{key}", lang) for key in table.columns]
    return table.to_csv(index=False, sep=";").encode("utf-8-sig")


def _table(keys: tuple[str, ...], rows: list[tuple], lang: str) -> str:
    """Строит таблицу и экранирует каждую ячейку."""
    head = "".join(f"<th>{escape(t(f'col.{key}', lang))}</th>" for key in keys)
    body = "".join(
        "<tr>" + "".join(f"<td>{escape(str(value))}</td>" for value in row) + "</tr>"
        for row in rows
    )
    return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"


def _transactions(rows: pd.DataFrame, lang: str) -> str:
    """Перечисляет операции дела с баллами."""
    keys = ("id", "when", "from", "to", "amount", "channel", "city", "score")
    values = [
        (row.transaction_id,
         t("report.datetime", lang, day=row.timestamp, year=row.timestamp.year,
           time=f"{row.timestamp:%H:%M}"),
         row.sender_account, row.receiver_account, money(row.amount, lang),
         _channel(row.channel, lang), city(row.city, lang), row.risk_score)
        for row in rows.itertuples(index=False)
    ]
    return _table(keys, values, lang)


def _sheet(width: int, height: int) -> str:
    """Выбирает вид листа по пропорциям графа."""
    if width > _WIDE * height:
        return "wide"
    return "tall" if height > _TALL * width else "usual"


def _graph(analysis: Analysis, case: Case, lang: str) -> tuple[str, str]:
    """Возвращает граф, уменьшенный под лист, и вид листа.

    Код plotly лежит внутри страницы, поэтому интернет для просмотра не нужен.
    """
    figure = case_figure(analysis, case, lang)
    width, height = figure.layout.width, figure.layout.height - _TITLE_SPACE
    figure.update_layout(title=None, margin_t=0, height=height)
    sheet = _sheet(width, height)
    _, limit_x, limit_y = _SHEETS[sheet]
    scale = min(1, limit_x / width, limit_y / height)
    plot = figure.to_html(full_html=False, include_plotlyjs=True, config={"staticPlot": True})
    return (
        f'<section{" class=own-sheet" if sheet == "tall" else ""}>'
        f'<h2>{escape(t("report.route", lang))}</h2>'
        f'<div class="muted">{escape(t("graph.hint", lang))}</div>'
        f'<div class="graph" style="width:{width * scale:.0f}px;height:{height * scale:.0f}px">'
        f'<div style="width:{width}px;transform:scale({scale:.4f})">{plot}</div></div></section>'
    ), sheet


def _header(case: Case, level: str, lang: str) -> str:
    """Показывает схему, сумму, балл, уровень и дату составления."""
    today = datetime.now()
    created = t("report.created", lang, day=today, year=today.year)
    facts = " · ".join((money(case.amount, lang), t("cases.score", lang, score=case.score),
                        t(f"level.{level}", lang)))
    return (
        f"<header><h1>{escape(t(f'scheme.{case.scheme}', lang))}</h1>"
        f'<div class="muted">{escape(t("report.title", lang, id=case.id))} · {escape(created)}</div>'
        f'<div class="facts">{escape(facts)}</div></header>'
    )


def _explanation(case: Case, lang: str) -> str:
    """Ставит рядом причины и возможное обычное объяснение."""
    items = "".join(f"<li>{escape(msg(reason, lang))}</li>" for reason in case.reasons)
    return (
        f'<div class="columns"><section><h2>{escape(t("cases.why", lang))}</h2><ul>{items}</ul>'
        f'</section><section><h2>{escape(t("cases.ordinary", lang))}</h2>'
        f"<p>{escape(msg(case.innocent, lang))}</p></section></div>"
    )


def _accounts_and_note(case: Case, note: str, lang: str) -> str:
    """Ставит рядом счета с ролями и заметку аналитика."""
    roles = [(account, t(f"role.{role}", lang)) for account, role in case.roles.items()]
    text = note if note.strip() else t("report.no_note", lang)
    return (
        f'<div class="columns"><section><h2>{escape(t("route.accounts", lang))}</h2>'
        f'{_table(("account", "role"), roles, lang)}</section>'
        f'<section><h2>{escape(t("route.note", lang))}</h2>'
        f'<div class="note">{escape(text)}</div></section></div>'
    )


def case_html(analysis: Analysis, case: Case, note: str, lang: str) -> bytes:
    """Возвращает отчёт по делу: самостоятельную HTML-страницу для печати в PDF."""
    df = analysis.df.set_index("transaction_id", drop=False).loc[case.tx_ids]
    rows = _scored(analysis, df.reset_index(drop=True))
    # Балл дела равен наибольшему баллу его операций, поэтому уровень у них общий.
    level = rows.loc[rows["risk_score"].idxmax(), "level"]
    graph, sheet = _graph(analysis, case, lang)
    tables = (f'<h2>{escape(t("cases.rows", lang))}</h2>{_transactions(rows, lang)}'
              f"{_accounts_and_note(case, note, lang)}")
    # Высокий граф идёт после таблиц, чтобы первый лист не остался полупустым.
    content = tables + graph if sheet == "tall" else graph + tables
    page = (
        f'<!DOCTYPE html><html lang="{escape(lang)}"><head><meta charset="utf-8">'
        f"<title>{escape(t('report.title', lang, id=case.id))}</title>"
        f"<style>{_STYLE % _SHEETS[sheet][:2]}</style></head><body>"
        f"{_header(case, level, lang)}{_explanation(case, lang)}{content}"
        f'<footer>{escape(t("report.hint", lang))}</footer></body></html>'
    )
    return page.encode("utf-8")
