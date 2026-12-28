"""Прямые связи счёта, в том числе вне найденных дел."""

from html import escape

import streamlit as st

from trace.graph import neighbors_figure
from trace.i18n import t
from ui.common import transaction_table


def save_hops() -> None:
    """Запоминает глубину независимо от присутствия переключателя на странице."""
    st.session_state.neighbor_hops = st.session_state.hops_input


def hops_choice(lang: str) -> int:
    """Предлагает один или два шага и сохраняет выбор при смене языка."""
    state = st.session_state
    state.hops_input = state.get("neighbor_hops", 1)
    return st.radio(t("neighbors.depth", lang), (1, 2), key="hops_input", horizontal=True,
                    format_func=lambda n: t("neighbors.hops", lang, n=n), on_change=save_hops)


def back_button(lang: str) -> None:
    """Возвращает туда, откуда открыли связи: к маршруту дела или к счетам."""
    if st.session_state.get("neighbor_from") == "route":
        label, target = "neighbors.back_route", {"section": "route"}
    else:
        label, target = "review.back", {"section": "cases", "review_tab": "accounts"}
    st.button(t(label, lang), key="back_accounts", on_click=st.session_state.update,
              kwargs={"neighbor_account": None, **target})


def render(lang: str) -> None:
    """Показывает граф и только операции выбранного счёта."""
    analysis = st.session_state.analysis
    account = st.session_state.neighbor_account
    df = analysis.df
    rows = df[(df.sender_account == account) | (df.receiver_account == account)]
    with st.container(key="review_grid"):
        heading, back = st.columns([3, 1])
        title = t("graph.neighbors_title", lang, account=account)
        heading.html(f'<h1>{escape(title)}</h1><div class="muted">{t("review.flows", lang)}</div>')
        with back:
            back_button(lang)
        figure = neighbors_figure(analysis, account, lang, hops=hops_choice(lang))
        direct = rows[rows.sender_account != rows.receiver_account]
        if figure.data:
            figure.update_layout(title=None, font_family="Golos Text, system-ui")
            size = figure.layout.meta
            if size["shown"] < size["total"]:
                st.html(f'<div class="muted">{t("graph.shown", lang, **size)}</div>')
            # На узком экране граф прокручивается: при сжатии узлы закроют наконечники.
            st.html(f"<style>.st-key-neighbors_graph {{ min-width: {figure.layout.width}px; }}</style>")
            with st.container(key="neighbors_scroll"):
                st.plotly_chart(figure, key="neighbors_graph", theme=None, width="content",
                                config={"displayModeBar": False})
        if direct.empty:
            st.write(t("review.no_neighbors", lang))
        st.html(f'<h2>{t("review.related", lang)}</h2>')
        transaction_table(rows.sort_values("timestamp"), lang)
