"""Группы дел, связанных общими счетами."""

from html import escape

import streamlit as st

from trace.graph import group_figure
from trace.groups import Group, find_groups
from trace.i18n import money, t
from ui.review_tables import open_case


def group_list(lang: str, groups: list[Group], selected: Group) -> None:
    """Показывает все группы и выделяет выбранную."""
    st.html(f'<h1>{t("groups.title", lang, n=len(groups))}</h1>'
            f'<div class="muted">{t("groups.order", lang)}</div>')
    for group in groups:
        title = t("graph.group_title", lang, id=group.id)
        # Неразрывные пробелы не дают сумме перейти на новую строку посреди числа.
        detail = " · ".join((t("groups.cases", lang, n=len(group.case_ids)),
                             t("groups.accounts", lang, n=len(group.accounts)),
                             money(group.amount, lang).replace(" ", "\u00a0")))
        st.button(f"**{group.score}** **{title}**  \n{detail}", key=f"group_{group.id}",
                  type="primary" if group.id == selected.id else "secondary",
                  on_click=st.session_state.update, kwargs={"group_id": group.id})


def heading(lang: str, group: Group) -> None:
    """Выводит размер группы, сумму, наибольший балл и общие счета."""
    info = " · ".join((t("groups.accounts", lang, n=len(group.accounts)),
                       t("groups.cases", lang, n=len(group.case_ids)),
                       t("groups.transactions", lang, n=len(group.tx_ids)),
                       money(group.amount, lang)))
    st.html(f'<div class="case-head"><div><h1>{t("graph.group_title", lang, id=group.id)}</h1>'
            f'<div class="muted">{info}</div></div><div class="risk">'
            f'<strong>{t("cases.score", lang, score=group.score)}</strong>'
            f'{t("groups.score", lang)}</div></div>')
    shared = t("groups.no_shared", lang)
    if group.shared:
        shared = (f'<b>{escape(", ".join(map(str, group.shared)))}</b>'
                  f'<div class="muted">{t("groups.shared_hint", lang)}</div>')
    st.html(f'<h2>{t("groups.shared", lang)}</h2><div>{shared}</div>')
    st.html(f'<div class="start-hint">{t("groups.note", lang)}</div>')


def graph(lang: str, group: Group) -> None:
    """Показывает граф в исходном размере, на узком экране он прокручивается."""
    figure = group_figure(st.session_state.analysis, group, lang)
    # Заголовок уже есть на экране, место над графом нужно только легенде.
    figure.update_layout(title=None, font_family="Golos Text, system-ui",
                         margin_t=40, height=figure.layout.height - 50)
    st.html(f'<div class="muted">{t("groups.flows", lang)}</div>')
    st.html(f"<style>.st-key-group_graph {{ min-width: {figure.layout.width}px; }}</style>")
    with st.container(key="group_scroll"):
        st.plotly_chart(figure, key="group_graph", theme=None, width="content",
                        config={"displayModeBar": False})


def case_links(lang: str, group: Group) -> None:
    """Перечисляет дела группы с переходом к каждому."""
    cases = {case.id: case for case in st.session_state.analysis.cases}
    st.html(f'<h2>{t("groups.list", lang)}</h2>')
    with st.container(key="group_cases"):
        for case_id in group.case_ids:
            case = cases[case_id]
            info, button = st.columns([2, 1], vertical_alignment="center")
            title = t("review.case_choice", lang, id=case_id,
                      scheme=t(f"scheme.{case.scheme}", lang))
            detail = t("cases.item", lang, amount=case.amount, day=case.start_time)
            score = t("cases.score", lang, score=case.score)
            info.html(f'<b>{title}</b><div class="muted">{score} · {detail}</div>')
            button.button(t("review.case", lang), key=f"group_case_{case_id}",
                          on_click=open_case, args=(case,))


def render(lang: str) -> None:
    """Показывает список групп и подробности выбранной."""
    groups = find_groups(st.session_state.analysis)
    if not groups:
        with st.container(key="empty"):
            st.write(t("groups.empty", lang))
        return
    chosen = st.session_state.get("group_id")
    selected = next((group for group in groups if group.id == chosen), groups[0])
    # Те же ключи, что у списка дел: обе вкладки выглядят одинаково.
    with st.container(key="cases_page"):
        left, right = st.columns([1, 2.9])
        with left, st.container(key="case_list"):
            group_list(lang, groups, selected)
        with right, st.container(key="details"):
            heading(lang, selected)
            graph(lang, selected)
            case_links(lang, selected)
