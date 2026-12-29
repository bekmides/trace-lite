"""Состояние текущего файла и выбора аналитика вне жизненного цикла виджетов."""

import streamlit as st

from trace.i18n import t
from trace.models import Analysis, Case


def navigate(section: str) -> None:
    """Меняет только раздел."""
    st.session_state.section = section


def select_case(case: Case) -> None:
    """Начинает просмотр другого дела с полного маршрута."""
    state = st.session_state
    state.neighbor_account = None
    if case.id != state.case_id:
        state.case_id = case.id
        state.account = case.start_account
        state.step = len(case.tx_ids)


def accept(analysis: Analysis, filename: str) -> None:
    """Заменяет рабочий набор только после успешного анализа."""
    st.session_state.update(analysis=analysis, filename=filename, errors=[],
                            case_id=None, account=None, step=0, marks={}, notes={}, explanations={},
                            review_tab="cases", risk_filter="all", tx_search="",
                            review_tx=None, review_account=None, group_id=1,
                            neighbor_account=None,
                            neighbor_from="accounts", neighbor_hops=1)
    if analysis.cases:
        select_case(max(analysis.cases, key=lambda case: case.score))


def current_case(lang: str) -> Case | None:
    """Находит открытое дело по постоянному идентификатору."""
    state = st.session_state
    for case in state.analysis.cases:
        if case.id == state.case_id:
            return case
    with st.container(key="empty"):
        st.write(t("empty.cases", lang))
        st.button(t("nav.data", lang), key="to_data", on_click=navigate, args=("data",))
    return None


def mark(code: str) -> None:
    """Повторное нажатие снимает отметку с дела."""
    state = st.session_state
    if state.marks.get(state.case_id) == code:
        del state.marks[state.case_id]
    else:
        state.marks[state.case_id] = code
