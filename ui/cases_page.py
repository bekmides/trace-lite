"""Выбор дела, причины и операции."""

from html import escape

import streamlit as st

from trace.config import DEFAULT
from trace.i18n import msg, t
from trace.models import Case
from trace.score import level_of
from ui.common import case_rows, mark_button, transaction_table
from ui import groups_page, review_tables
from ui.state import current_case, select_case


def case_list(lang: str, selected: Case) -> None:
    """Сортирует дела по полученному баллу и выделяет текущее."""
    cases = st.session_state.analysis.cases
    st.html(f'<h1>{t("cases.title", lang, n=len(cases))}</h1>'
            f'<div class="muted">{t("cases.order", lang)}</div>')
    for case in sorted(cases, key=lambda item: item.score, reverse=True):
        scheme = t(f"scheme.{case.scheme}", lang)
        detail = t("cases.item", lang, amount=case.amount, day=case.start_time)
        code = st.session_state.marks.get(case.id)
        if code:
            detail += " · " + t(f"status.{code}", lang)
        st.button(f"**{case.score}** **{scheme}**  \n{detail}", key=f"case_{case.id}",
                  type="primary" if case.id == selected.id else "secondary",
                  on_click=select_case, args=(case,))


def explanation(lang: str, case: Case) -> None:
    """Выводит готовый балл и объяснения из анализа."""
    title = t(f"scheme.{case.scheme}", lang)
    info = t("cases.info", lang, id=case.id, amount=case.amount, day=case.start_time)
    score = t("cases.score", lang, score=case.score)
    level = t(f"level.{level_of(case.score, DEFAULT)}", lang)
    st.html(f'<div class="case-head"><div><h1>{title}</h1><div class="muted">{info}</div>'
            f'</div><div class="risk"><strong>{score}</strong>{level}</div></div>')
    reasons, ordinary = st.columns(2)
    items = "".join(f"<li>{escape(msg(reason, lang))}</li>" for reason in case.reasons)
    reasons.html(f'<h2>{t("cases.why", lang)}</h2><ul>{items}</ul>')
    ordinary.html(f'<h2>{t("cases.ordinary", lang)}</h2>'
                  f'<div>{escape(msg(case.innocent, lang))}</div>')


def details(lang: str, case: Case) -> None:
    """Связывает разбор дела с маршрутом и отметками."""
    explanation(lang, case)
    with st.container(key="start"):
        hint, button = st.columns([2, 1], vertical_alignment="center")
        hint.html(f'{t("cases.start", lang)} <b>{escape(str(case.start_account))}</b>')
        button.button(t("cases.route", lang), key="to_route", type="primary",
                      on_click=st.session_state.update,
                      kwargs={"section": "route", "neighbor_account": None})
    st.html(f'<h2>{t("cases.rows", lang)}</h2>')
    transaction_table(case_rows(case), lang)
    with st.container(key="actions"):
        check, normal = st.columns([1, 1.25])
        with check:
            mark_button(lang)
        with normal:
            mark_button(lang, "normal")


def cases(lang: str) -> None:
    """Показывает список и подробности выбранного дела."""
    if not st.session_state.analysis.cases:
        with st.container(key="empty"):
            st.write(t("empty.cases", lang))
            st.button(t("review.medium", lang), key="medium_transactions",
                      on_click=st.session_state.update,
                      kwargs={"review_tab": "transactions", "risk_filter": "medium", "tx_search": ""})
        return
    case = current_case(lang)
    if case:
        with st.container(key="cases_page"):
            left, right = st.columns([1, 2.9])
            with left, st.container(key="case_list"):
                case_list(lang, case)
            with right, st.container(key="details"):
                details(lang, case)


def render(lang: str) -> None:
    """Переключает представления, не меняя выбранное дело и его заметки."""
    views = {"cases": cases, "transactions": review_tables.transactions,
             "accounts": review_tables.accounts, "groups": groups_page.render}
    selected = st.session_state.setdefault("review_tab", "cases")
    with st.container(key="review_tabs"):
        for code in views:
            label = "nav.cases" if code == "cases" else f"review.{code}"
            st.button(t(label, lang), key=f"view_{code}",
                      type="primary" if code == selected else "secondary",
                      on_click=st.session_state.update, kwargs={"review_tab": code})
    views[selected](lang)
