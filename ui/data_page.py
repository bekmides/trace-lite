"""Загрузка и обзор операций по результатам проверки файла."""

from html import escape
from pathlib import Path
from typing import IO

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from trace.i18n import date, money, msg, t
from trace.load import REQUIRED, load_csv
from trace.models import Analysis, Msg
from trace.pipeline import analyze
from ui.common import transaction_table
from ui.state import accept, navigate

DEMO = Path(__file__).resolve().parents[1] / "data" / "transactions.csv"


@st.cache_data(show_spinner=False)
def cached_analysis(df: pd.DataFrame) -> Analysis:
    """Кеширует только результат расчёта, без языка и текстов интерфейса."""
    return analyze(df)


def load(source: str | IO, filename: str) -> None:
    """Передаёт файл загрузчику и сохраняет прежний анализ при ошибках."""
    result = load_csv(source)
    state = st.session_state
    state.warnings = result.warnings
    if result.df is None or result.errors:
        state.errors = result.errors or [Msg("error.file_unreadable")]
        return
    try:
        analysis = cached_analysis(result.df)
    except (KeyError, TypeError, ValueError, OverflowError):
        # Пока загрузчик пропускает часть неполных таблиц до этапа анализа.
        state.errors = [Msg("error.analysis")]
        return
    accept(analysis, filename)


def open_demo() -> None:
    """Убирает из поля выбора имя предыдущего файла при открытии демо."""
    st.session_state.demo = True
    load(str(DEMO), DEMO.name)


def upload() -> None:
    """Обрабатывает только новый выбор файла, а не каждую перерисовку."""
    file = st.session_state.csv_file
    if file is not None:
        st.session_state.demo = False
        load(file, file.name)


def controls(lang: str, *, welcome: bool = False) -> None:
    """Использует одни и те же кнопки до и после загрузки файла."""
    with st.container(key="upload"):
        if welcome:
            demo, file = st.columns(2)
        else:
            intro, demo, file = st.columns([3, 1, 1], vertical_alignment="center")
            intro.html(f'<h1>{t("data.title", lang)}</h1>'
                       f'<div class="muted">{t("data.hint", lang)}</div>')
        demo.button(t("data.demo", lang), key="open_demo", type="primary",
                    on_click=open_demo)
        # У виджета может остаться подпись предыдущего файла при открытии демо.
        if st.session_state.get("demo"):
            file = file.container(key="demo_picker")
        file.file_uploader(t("data.csv", lang), type=["csv"], key="csv_file",
                           label_visibility="collapsed", on_change=upload)


def welcome_panel(lang: str) -> None:
    """Показывает назначение системы и точные имена колонок из загрузчика."""
    with st.container(key="welcome"):
        st.html(f'<h1>{t("data.title", lang)}</h1>'
                f'<div class="muted">{t("data.intro", lang)}</div>')
        controls(lang, welcome=True)
        columns = "".join(f"<li>{escape(name)}</li>" for name in REQUIRED)
        st.html(f'<h2>{t("data.required", lang)}</h2><ul>{columns}</ul>')


def summary(lang: str) -> None:
    """Показывает итоги либо сообщения о последней попытке загрузки."""
    state = st.session_state
    with st.container(key="summary"):
        if state.errors:
            for error in state.errors:
                st.html(f'<div role="alert" class="risk">{escape(msg(error, lang))}</div>')
            if state.analysis:
                text = t("data.previous", lang, filename=state.filename)
                st.html(f'<div class="muted">{escape(text)}</div>')
        else:
            stats = state.analysis.stats
            status = "data.warning" if state.warnings else "data.valid"
            values = [f'{stats[k]:,}'.replace(",", " ") for k in ("transactions", "accounts")]
            values.extend([money(stats["total_amount"], lang), t(status, lang)])
            names = ("transactions", "accounts", "amount", "validation")
            items = "".join(f'<div>{t("data." + key, lang)}<strong>{value}</strong></div>'
                            for key, value in zip(names, values))
            st.html(f'<div class="totals">{items}</div>')
        for warning in state.warnings:
            st.html(f'<div class="risk">{escape(msg(warning, lang))}</div>')


def chart_title(days: pd.Index, lang: str) -> str:
    """Указывает месяц и год, только если они общие для всего файла."""
    first, last = days[0], days[-1]
    if (first.year, first.month) != (last.year, last.month):
        return t("data.daily", lang)
    return t("data.month", lang, month=t(f"month_name.{first.month}", lang), year=first.year)


def daily_chart(df: pd.DataFrame, lang: str) -> None:
    """Строит столбцы по датам операций с подписями на выбранном языке."""
    counts = df.groupby(df.timestamp.dt.date).size()
    days = counts.index
    st.html(f"<h2>{chart_title(days, lang)}</h2>")
    labels = [date(day, lang) for day in days]
    ticks = sorted({0, (len(days) - 1) // 2, len(days) - 1})
    figure = go.Figure(go.Bar(
        x=list(range(len(days))), y=counts.tolist(), customdata=labels,
        marker_color="#AAC8EA", hovertemplate="%{customdata} · %{y}<extra></extra>",
    ))
    figure.update_layout(
        dragmode=False, height=134, margin=dict(l=0, r=0, t=0, b=24), bargap=0.16,
        font=dict(family="Golos Text, system-ui", color="#5A6878", size=12),
        plot_bgcolor="white", paper_bgcolor="white", yaxis_visible=False, yaxis_fixedrange=True,
        xaxis=dict(visible=False, fixedrange=True, range=[-0.5, len(days) - 0.5]),
    )
    for i in ticks:
        x = i / (len(days) - 1) if len(days) > 1 else 0.5
        figure.add_annotation(xref="paper", yref="paper", x=x, y=0, yshift=-6,
                              yanchor="top", text=labels[i], showarrow=False)
    st.plotly_chart(figure, key="daily", theme=None, config={"displayModeBar": False})


def render(lang: str) -> None:
    """Показывает выбор файла, итоги, распределение по дням и первые строки."""
    with st.container(key="data_page"):
        analysis = st.session_state.analysis
        if not analysis and not st.session_state.get("errors"):
            welcome_panel(lang)
            return
        controls(lang)
        summary(lang)
        if not analysis or analysis.df.empty:
            return
        with st.container(key="daily_panel"):
            daily_chart(analysis.df, lang)
        with st.container(key="preview"):
            st.html(f'<h2>{t("data.preview", lang)}</h2>')
            transaction_table(analysis.df.head(6), lang, preview=True)
        st.button(t("data.cases", lang), key="show_cases", type="primary",
                  on_click=navigate, args=("cases",))
