"""Точка входа TRACE Lite: streamlit run app.py."""

import streamlit as st

from trace.i18n import FALLBACK, LANGS, t
from ui import cases_page, data_page, neighbors, route_page, theme
from ui.state import navigate

PAGES = {"data": data_page.render, "cases": cases_page.render, "route": route_page.render}


def language() -> str:
    """При открытии читает язык из адреса, затем синхронизирует адрес с выбором."""
    requested = st.query_params.get("lang", FALLBACK)
    lang = st.session_state.setdefault("lang", requested if requested in LANGS else FALLBACK)
    if st.query_params.get("lang") != lang:
        st.query_params["lang"] = lang
    return lang


def header(lang: str) -> None:
    """Показывает общую навигацию, напоминание и переключатель языка."""
    with st.container(key="topbar"):
        brand, pages, hint, languages = st.columns([1, 3, 5, 1], vertical_alignment="center")
        brand.html(f'<div class="brand">{t("app.name", lang)}</div>')
        with pages:
            for column, page in zip(st.columns([1, 0.8, 1.12]), PAGES):
                active = page == st.session_state.section
                column.button(t(f"nav.{page}", lang), key=f"nav_{page}",
                              type="primary" if active else "secondary",
                              on_click=navigate, args=(page,))
        hint.html(f'<div class="disclaimer">{t("app.disclaimer", lang)}</div>')
        with languages:
            for column, code in zip(st.columns(2), LANGS):
                column.button(t(f"lang.{code}", lang), key=f"lang_{code}",
                              type="primary" if lang == code else "secondary",
                              on_click=st.session_state.update, kwargs={"lang": code})


def main() -> None:
    """Выбирает раздел, оставляя данные и работу аналитика в сессии."""
    st.set_page_config(page_title=t("app.name", FALLBACK), layout="wide")
    lang = language()
    theme.apply()
    st.session_state.setdefault("section", "data")
    st.session_state.setdefault("analysis", None)
    header(lang)
    section = st.session_state.section
    if section != "data" and not st.session_state.analysis:
        with st.container(key="empty"):
            st.write(t("empty.data", lang))
            st.button(t("nav.data", lang), key="to_data", on_click=navigate, args=("data",))
    elif section == "route" and st.session_state.get("neighbor_account") is not None:
        neighbors.render(lang)
    else:
        PAGES[section](lang)


main()
