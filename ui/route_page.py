"""Маршрут, выбор счёта и заметка по делу."""

from html import escape

import pandas as pd
import streamlit as st

from trace.assistant import explain, facts
from trace.graph import case_figure
from trace.i18n import money, t
from trace.models import Case
from trace.report import account_csv, case_html
from ui.common import case_rows, mark_button, transaction_table
from ui.state import current_case


def advance(total: int) -> None:
    """Переходит к следующему переводу или начинает с первого."""
    st.session_state.step = st.session_state.step % total + 1


def save_step() -> None:
    """Запоминает шаг независимо от присутствия ползунка на странице."""
    st.session_state.step = st.session_state.route_step


def timeline(rows: pd.DataFrame, lang: str) -> None:
    """Управляет просмотром по шагам и описывает текущий перевод."""
    state = st.session_state
    total = len(rows)
    with st.container(key="timeline"):
        button, label, slider = st.columns([1.5, 1, 3], vertical_alignment="center")
        button.button(t("route.next", lang), key="next", type="primary",
                      on_click=advance, args=(total,), disabled=total < 2)
        title = t("route.step", lang, step=state.step, total=total)
        label.html(f"<b>{title}</b>")
        if total > 1:
            state.route_step = state.step
            slider.slider(t("route.slider", lang), 1, total, key="route_step",
                          label_visibility="collapsed", on_change=save_step)
    row = rows.iloc[state.step - 1]
    summary = t("route.transfer", lang, day=row.timestamp, time=f"{row.timestamp:%H:%M}",
                sender=row.sender_account, receiver=row.receiver_account, amount=row.amount)
    st.html(f'<div>{escape(summary)}</div>')


def route(rows: pd.DataFrame, case: Case, lang: str) -> None:
    """Вызывает граф с текущим языком, шагом и выделенным счётом."""
    state = st.session_state
    scheme = t(f"scheme.{case.scheme}", lang)
    title = t("graph.case_title", lang, scheme=scheme, amount=case.amount)
    st.html(f'<h1>{title}</h1><div class="muted">{t("graph.hint", lang)}</div>')
    figure = case_figure(state.analysis, case, lang, step=state.step, selected=state.account)
    figure.update_layout(title=None, font_family="Golos Text, system-ui")
    st.plotly_chart(figure, key="graph", theme=None, config={"displayModeBar": False})
    timeline(rows, lang)
    st.html(f'<h2>{t("cases.rows", lang)}</h2>')
    transaction_table(rows, lang)


def accounts(rows: pd.DataFrame, case: Case, lang: str) -> None:
    """Показывает роль и суммы входящих и исходящих переводов в деле."""
    selected = st.session_state.account
    st.html(f'<h2>{t("route.accounts", lang)}</h2>')
    with st.container(key="accounts"):
        for i, account in enumerate(case.roles):
            st.button(str(account), key=f"account_{i}",
                      type="primary" if selected == account else "secondary",
                      on_click=st.session_state.update, kwargs={"account": account})
    title = t("route.account", lang, account=selected)
    role = t(f"role.{case.roles[selected]}", lang)
    st.html(f'<h1>{escape(title)}</h1><div class="muted">{role}</div>')
    for key, column in (("received", "receiver_account"), ("sent", "sender_account")):
        amount = rows.loc[rows[column] == selected, "amount"].sum()
        st.html(f'<div class="flow">{t("route." + key, lang)}<b>{money(amount, lang)}</b></div>')
    if selected == case.start_account:
        st.html(f'<div class="start-hint">{t("route.start", lang)}</div>')
    st.button(t("review.neighbors", lang), key="route_neighbors",
              on_click=st.session_state.update,
              kwargs={"neighbor_account": selected, "neighbor_from": "route"})


@st.fragment
def explanation(case: Case, lang: str) -> None:
    """Объясняет выбранный счёт и подписывает, кто написал текст.

    Обновляется отдельно, чтобы ожидание модели не перерисовывало граф.
    """
    state = st.session_state
    # Один счёт бывает в нескольких делах, и объяснения там разные.
    key = (case.id, state.account, lang)
    saved = state.setdefault("explanations", {})
    pressed = st.button(t("explain.button", lang), key="explain")
    # Справку без ИИ можно запросить снова: вдруг Ollama уже запустили.
    if pressed and not (key in saved and saved[key].by_ai):
        with st.spinner(t("explain.wait", lang)):
            saved[key] = explain(facts(state.analysis, case, state.account, lang), lang)
    if key in saved:
        text = escape(saved[key].text).replace("\n", "<br>")
        source = t("explain.by_ai" if saved[key].by_ai else "explain.by_rules", lang)
        st.html(f'<div class="start-hint">{text}</div><div class="muted">{escape(source)}</div>')


def save_note() -> None:
    """Сохраняет заметку отдельно от поля ввода."""
    state = st.session_state
    state.notes[state.case_id] = state.case_note


@st.fragment
def actions(case: Case, lang: str) -> None:
    """Сохраняет заметку и предлагает отчёт по делу и операции выбранного счёта.

    Обновляется отдельно от графа: иначе щелчок сразу после ввода заметки
    успевает скачать отчёт без неё.
    """
    state = st.session_state
    note = state.notes.get(case.id, "")
    state.case_note = note
    st.text_area(t("route.note", lang), height=96, key="case_note", on_change=save_note)
    mark_button(lang)
    st.download_button(t("route.report", lang), case_html(state.analysis, case, note, lang),
                       file_name=f"trace-{case.id}-{lang}.html", mime="text/html",
                       key="download")
    st.download_button(t("route.csv", lang), account_csv(state.analysis, state.account, lang),
                       file_name=f"trace-{state.account}-{lang}.csv", mime="text/csv",
                       key="download_csv")


def render(lang: str) -> None:
    """Располагает схему и панель работы с делом рядом."""
    case = current_case(lang)
    if case:
        rows = case_rows(case)
        with st.container(key="route_page"):
            left, right = st.columns([3.4, 1])
            with left, st.container(key="route"):
                route(rows, case, lang)
            with right, st.container(key="account_panel"):
                accounts(rows, case, lang)
                explanation(case, lang)
                actions(case, lang)
