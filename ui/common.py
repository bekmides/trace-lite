"""Общие элементы экрана данных и просмотра дела."""

from html import escape

import pandas as pd
import streamlit as st

from trace.i18n import city, date, money, t
from trace.models import Case
from ui.state import mark


def case_rows(case: Case) -> pd.DataFrame:
    """Берёт операции в порядке, в котором они перечислены в деле."""
    df = st.session_state.analysis.df
    return df.set_index("transaction_id", drop=False).loc[case.tx_ids]


def channel_name(code: str, lang: str) -> str:
    """Переводит известные каналы, сохраняя прочие значения файла."""
    if code in ("atm", "mobile", "card", "web"):
        return t(f"channel.{code}", lang)
    return str(code)


def transaction_table(rows: pd.DataFrame, lang: str, *, preview: bool = False) -> None:
    """Показывает исходные номера счетов и локализованные поля операций."""
    labels = ("datetime", "sender", "receiver") if preview else ("when", "from", "to")
    columns = ("id", *labels, "amount", "channel", "city")
    header = "".join(f'<th>{t("col." + key, lang)}</th>' for key in columns)
    body = []
    for row in rows.itertuples(index=False):
        channel = channel_name(getattr(row, "channel", ""), lang)
        values = (row.transaction_id, f"{date(row.timestamp, lang)}, {row.timestamp:%H:%M}",
                  row.sender_account, row.receiver_account, money(row.amount, lang),
                  channel, city(getattr(row, "city", ""), lang))
        cells = "".join(f"<td>{escape(str(value))}</td>" for value in values)
        body.append(f"<tr>{cells}</tr>")
    st.html(f'<div class="table-scroll"><table><thead><tr>{header}</tr></thead>'
            f'<tbody>{"".join(body)}</tbody></table></div>')


def mark_button(lang: str, code: str = "check") -> None:
    """Показывает действие или текущую отметку для выбранного дела."""
    active = st.session_state.marks.get(st.session_state.case_id) == code
    action = "mark" if code == "check" else "normal"
    label = f"marked.{code}" if active else f"action.{action}"
    st.button(t(label, lang), key=f"mark_{code}", on_click=mark, args=(code,),
              type="primary" if active or code == "check" else "secondary")
