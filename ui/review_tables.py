"""Таблицы операций и счетов с переходами по исходным идентификаторам."""

from html import escape
from inspect import signature
from textwrap import wrap

import pandas as pd
import streamlit as st

from trace.i18n import city, date, money, msg, t
from trace.models import LEVELS, Analysis, Case, Msg
from ui.common import channel_name
from ui.state import select_case


def transaction_rows(analysis: Analysis, level: str, query: str) -> pd.DataFrame:
    """Соединяет операции с результатами анализа и ищет по исходным полям."""
    scores = analysis.tx_scores.drop_duplicates("transaction_id")
    rows = analysis.df.merge(scores, on="transaction_id", how="left")
    if level != "all":
        rows = rows[rows.level == level]
    query = query.strip()
    if query:
        fields = ("transaction_id", "sender_account", "receiver_account")
        matches = [rows[key].astype(str).str.contains(query, regex=False, case=False)
                   for key in fields]
        rows = rows[matches[0] | matches[1] | matches[2]]
    return rows.sort_values("risk_score", ascending=False, kind="stable").reset_index(drop=True)


def account_rows(analysis: Analysis) -> pd.DataFrame:
    """Дополняет готовые оценки оборотами по всем операциям файла."""
    rows = analysis.account_scores.copy()
    for name, column in (("received", "receiver_account"), ("sent", "sender_account")):
        totals = analysis.df.groupby(column)["amount"].sum()
        rows[name] = rows.account.map(totals).fillna(0)
    return rows.sort_values("risk_score", ascending=False, kind="stable").reset_index(drop=True)


def reasons(messages: list[Msg], lang: str) -> str:
    """Раскрывает сообщения при отображении на текущем языке."""
    return " · ".join(msg(item, lang) for item in messages) or "—"


def table_values(rows: pd.DataFrame, lang: str) -> pd.DataFrame:
    """Готовит только видимые значения, не меняя исходные коды и числа."""
    values = pd.DataFrame(index=rows.index)
    values["score"] = rows.risk_score
    values["level"] = [t(f"level.{code}", lang) for code in rows.level]
    if "account" in rows:
        values["account"] = rows.account
        values["role"] = [t(f"role.{code}", lang) if code else "—" for code in rows.role]
    values["reasons"] = [reasons(items, lang) for items in rows.reasons]
    if "account" in rows:
        for key in ("received", "sent"):
            values[key] = [money(value, lang) for value in rows[key]]
    else:
        values["tx_id"] = rows.transaction_id
        values["datetime"] = [f"{date(day, lang)}, {day:%H:%M}" for day in rows.timestamp]
        values["sender"] = rows.sender_account
        values["receiver"] = rows.receiver_account
        values["amount"] = [money(value, lang) for value in rows.amount]
        values["channel"] = [channel_name(code, lang) for code in rows.channel]
        values["city"] = [city(name, lang) for name in rows.city]
    return values.rename(columns=lambda key: t(f"col.{key}", lang))


def row_height(texts: pd.Series, width: int) -> int:
    """Подбирает общую высоту строк, чтобы самая длинная причина вошла целиком."""
    # С запасом на широкие буквы: 8 пикселей на знак и 18 на строку текста.
    lines = max((len(wrap(text, width // 8)) for text in texts), default=1)
    return 35 if lines == 1 else 14 + 18 * lines


def column_widths(lang: str, accounts: bool) -> dict:
    """Оставляет место для полного уровня риска и номеров счетов."""
    widths = {"score": 60, "level": 138}
    if accounts:
        widths.update(account=105, role=230, reasons=440, received=130, sent=130)
    else:
        widths.update(reasons=345, tx_id=80, datetime=150, sender=106,
                      receiver=106, amount=111, channel=85, city=100)
    return {t(f"col.{name}", lang): st.column_config.Column(width=width)
            for name, width in widths.items()}


def selected_row(rows: pd.DataFrame, lang: str, column: str, field: str) -> pd.Series:
    """Хранит ID вместо номера строки, который меняется после фильтрации."""
    state = st.session_state
    key = f"{field}_grid"
    ids = rows[column]
    matches = rows.index[ids == state.get(field)]
    position = int(matches[0]) if len(matches) else 0
    state[field] = ids.iloc[position]

    def remember() -> None:
        """Сопоставляет щелчок со строкой именно показанной таблицы."""
        selection = state[key]["selection"]["rows"]
        if selection:
            state[field] = ids.iloc[selection[0]]

    # В ранних версиях Streamlit выбор строки доступен только для чтения.
    if "selection_default" in signature(st.dataframe).parameters:
        if key not in state or state[key]["selection"]["rows"] != [position]:
            state[key] = {"selection": {"rows": [position]}}
    config = column_widths(lang, "account" in rows)
    values = table_values(rows, lang)
    reason = t("col.reasons", lang)
    height = row_height(values[reason], config[reason]["width"])
    st.dataframe(values, column_config=config, key=key, hide_index=True, row_height=height,
                 height=min(560, 40 + height * len(rows)), on_select=remember,
                 selection_mode="single-row")
    return rows.iloc[position]


def filters(lang: str) -> None:
    """Сохраняет код уровня и поисковую строку при уходе из раздела."""
    state = st.session_state
    state.level_input = state.get("risk_filter", "all")
    state.search_input = state.get("tx_search", "")
    search, level = st.columns([2, 1])
    search.text_input(t("review.search", lang), key="search_input", on_change=save_filters)
    level.selectbox(t("review.filter", lang), ["all", *reversed(LEVELS)], key="level_input",
                    format_func=lambda code: t("review.all" if code == "all" else f"level.{code}", lang),
                    on_change=save_filters)


def save_filters() -> None:
    """Запоминает показанные фильтры независимо от виджетов."""
    state = st.session_state
    state.risk_filter = state.level_input
    state.tx_search = state.search_input


def open_case(case: Case) -> None:
    """Открывает связанное дело с сохранением отметок и заметок."""
    select_case(case)
    st.session_state.review_tab = "cases"


def case_action(row: pd.Series, lang: str) -> None:
    """Предлагает только дела, связанные с выбранной операцией."""
    linked = {case.id: case for case in st.session_state.analysis.cases if case.id in row.case_ids}
    if not linked:
        st.button(t("review.case", lang), key="open_case", disabled=True)
        st.html(f'<div class="muted">{t("review.no_case", lang)}</div>')
        return
    case_id = next(iter(linked))
    if len(linked) > 1:
        case_id = st.selectbox(
            t("nav.cases", lang), list(linked), key="linked_case",
            format_func=lambda i: t("review.case_choice", lang, id=i,
                                    scheme=t(f"scheme.{linked[i].scheme}", lang)),
        )
    st.button(t("review.case", lang), key="open_case", type="primary",
              on_click=open_case, args=(linked[case_id],))


def save_side() -> None:
    """Запоминает выбранную сторону перевода независимо от списка на экране."""
    st.session_state.tx_side = st.session_state.side_input


def transaction_actions(row: pd.Series, lang: str) -> None:
    """Показывает полные причины и выбор между отправителем и получателем."""
    title = t("review.transaction", lang, id=row.transaction_id)
    level = t(f"level.{row.level}", lang)
    st.html(f'<h2>{escape(title)} · {level}</h2>')
    if row.reasons:
        st.html(f'<div>{escape(reasons(row.reasons, lang))}</div>')
    with st.container(key="tx_actions"):
        case, party, button = st.columns([1, 1.6, 1])
        with case:
            case_action(row, lang)
        sides = {"sender": row.sender_account, "receiver": row.receiver_account}
        # Без явного значения список показывает счёт предыдущей операции.
        st.session_state.side_input = st.session_state.get("tx_side", "sender")
        side = party.selectbox(
            t("col.account", lang), list(sides), key="side_input", label_visibility="collapsed",
            on_change=save_side,
            format_func=lambda code: t("review.side", lang, side=t(f"col.{code}", lang),
                                       account=sides[code]),
        )
        button.button(t("review.account", lang), key="open_account",
                      on_click=st.session_state.update,
                      kwargs={"review_tab": "accounts", "review_account": sides[side]})


def heading(rows: pd.DataFrame, lang: str, key: str) -> None:
    """Поясняет, как открыть сведения о строке."""
    st.html(f'<div class="grid-heading"><h2>{t(key, lang, n=len(rows))}</h2>'
            f'<span class="muted">{t("review.choose", lang)}</span></div>')


def transactions(lang: str) -> None:
    """Показывает операции и действия с выбранным переводом."""
    with st.container(key="review_grid"):
        filters(lang)
        state = st.session_state
        rows = transaction_rows(state.analysis, state.risk_filter, state.tx_search)
        if rows.empty:
            st.write(t("review.no_matches", lang))
            return
        heading(rows, lang, "review.count")
        row = selected_row(rows, lang, "transaction_id", "review_tx")
        transaction_actions(row, lang)


def accounts(lang: str) -> None:
    """Показывает счета с оборотами и переход к связям выбранного счёта."""
    with st.container(key="review_grid"):
        rows = account_rows(st.session_state.analysis)
        if rows.empty:
            st.write(t("review.no_accounts", lang))
            return
        heading(rows, lang, "review.account_count")
        row = selected_row(rows, lang, "account", "review_account")
        info, button = st.columns([3, 1])
        title = t("route.account", lang, account=row.account)
        level = t(f"level.{row.level}", lang)
        role = " · " + t(f"role.{row.role}", lang) if row.role else ""
        total = t("review.total", lang, received=row.received, sent=row.sent)
        score = t("cases.score", lang, score=row.risk_score)
        info.html(f'<h2>{escape(title)} · {score} · {level}{role}</h2><div class="muted">{total}</div>')
        button.button(t("review.neighbors", lang), key="show_neighbors", type="primary",
                      on_click=st.session_state.update,
                      kwargs={"neighbor_account": row.account, "section": "route",
                              "neighbor_from": "accounts"})
        if row.reasons:
            st.html(f'<div>{escape(reasons(row.reasons, lang))}</div>')
