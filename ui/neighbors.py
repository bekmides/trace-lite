"""Прямые связи счёта, в том числе вне найденных дел."""

from html import escape

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from trace.graph import neighbors_figure
from trace.i18n import money, t
from ui.common import transaction_table


def add_branch(figure: go.Figure, flows: pd.Series, side: int, lang: str) -> None:
    """Рисует участников с одной стороны и направляет стрелки по движению денег."""
    for index, (account, amount) in enumerate(flows.items()):
        y = (len(flows) - 1) / 2 - index
        label = f"<b>{escape(str(account))}</b><br>{money(amount, lang)}"
        figure.add_annotation(x=side, y=y, text=label, showarrow=False,
                              xanchor="right" if side < 0 else "left",
                              bgcolor="#EAF2FC", borderpad=6)
        start, end = ((-1, y), (0, 0)) if side < 0 else ((0, 0), (1, y))
        figure.add_annotation(ax=start[0], ay=start[1], x=end[0], y=end[1],
                              axref="x", ayref="y", xref="x", yref="y",
                              text="", showarrow=True, arrowhead=2, arrowwidth=1.4,
                              arrowcolor="#698DBE", standoff=48 if side < 0 else 2)


def direct_graph(rows: pd.DataFrame, account: str, lang: str) -> go.Figure:
    """Пока граф пуст, группирует переводы по соседу отдельно для каждого направления."""
    incoming = rows[rows.receiver_account == account].groupby("sender_account").amount.sum()
    outgoing = rows[rows.sender_account == account].groupby("receiver_account").amount.sum()
    count = max(len(incoming), len(outgoing), 1)
    figure = go.Figure()
    add_branch(figure, incoming.sort_values(ascending=False), -1, lang)
    add_branch(figure, outgoing.sort_values(ascending=False), 1, lang)
    figure.add_annotation(x=0, y=0, text=f"<b>{escape(str(account))}</b>", showarrow=False,
                          font_color="white", bgcolor="#1D56A8", borderpad=10)
    figure.update_layout(
        height=max(220, count * 60 + 20), margin=dict(l=120, r=120, t=10, b=10),
        xaxis=dict(visible=False, range=[-1, 1]), yaxis=dict(visible=False, range=[-count / 2, count / 2]),
        font=dict(family="Golos Text, system-ui", color="#1B2733", size=13),
        plot_bgcolor="white", paper_bgcolor="white",
    )
    return figure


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
            figure.update_layout(title=None)
            size = figure.layout.meta
            if size["shown"] < size["total"]:
                st.html(f'<div class="muted">{t("graph.shown", lang, **size)}</div>')
            # На узком экране граф прокручивается: при сжатии узлы закроют наконечники.
            st.html(f"<style>.st-key-neighbors_graph {{ min-width: {figure.layout.width}px; }}</style>")
            with st.container(key="neighbors_scroll"):
                st.plotly_chart(figure, key="neighbors_graph", width="content",
                                config={"displayModeBar": False})
        elif not direct.empty:
            with st.container(key="direct_graph"):
                st.plotly_chart(direct_graph(direct, account, lang), key="direct_flows",
                                theme=None, config={"staticPlot": True, "displayModeBar": False})
        else:
            st.write(t("review.no_neighbors", lang))
        st.html(f'<h2>{t("review.related", lang)}</h2>')
        transaction_table(rows.sort_values("timestamp"), lang)
