"""Связи счёта на расстоянии одного или двух шагов."""

from html import escape

import streamlit as st

from trace.graph import neighbors_figure
from trace.i18n import t
from ui.common import transaction_table


def hop_selector(lang: str) -> int:
    """Хранит глубину отдельно от подписей кнопок и шага маршрута дела."""
    hops = st.session_state.setdefault("neighbor_hops", 1)
    with st.container(key="neighbor_depth"):
        for n in (1, 2):
            st.button(t("review.hops", lang, n=n), key=f"neighbor_hops_{n}",
                      type="primary" if hops == n else "secondary",
                      on_click=st.session_state.update, kwargs={"neighbor_hops": n})
    return hops


def render(lang: str) -> None:
    """Меняет глубину графа, оставляя в таблице операции выбранного счёта."""
    analysis = st.session_state.analysis
    account = st.session_state.neighbor_account
    df = analysis.df
    rows = df[(df.sender_account == account) | (df.receiver_account == account)]
    with st.container(key="review_grid"):
        heading, back = st.columns([3, 1])
        back.button(t("review.back", lang), key="back_accounts", on_click=st.session_state.update,
                    kwargs={"section": "cases", "review_tab": "accounts"})
        hops = hop_selector(lang)
        figure = neighbors_figure(analysis, account, lang, hops=hops)
        # Заголовок графа также содержит число показанных счетов при ограничении выборки.
        title = figure.layout.title.text or t("graph.neighbors_title", lang, account=account)
        title = title.removeprefix("<b>").removesuffix("</b>")
        heading.html(f'<h1>{escape(title)}</h1><div class="muted">{t("review.flows", lang)}</div>')
        figure.update_layout(title=None, font_family="Golos Text, system-ui", margin_t=40)
        with st.container(key="neighbor_canvas"):
            st.plotly_chart(figure, key="neighbors_graph", theme=None, width="content",
                            config={"displayModeBar": False})
        if not (rows.sender_account != rows.receiver_account).any():
            st.write(t("review.no_neighbors", lang))
        st.html(f'<h2>{t("review.related", lang)}</h2>')
        transaction_table(rows.sort_values("timestamp"), lang)
