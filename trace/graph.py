"""Рисунки маршрута денег."""

from __future__ import annotations

import plotly.graph_objects as go

from trace.i18n import t
from trace.models import Analysis, Case


def case_figure(
    analysis: Analysis,
    case: Case,
    lang: str,
    step: int | None = None,
    selected: str | None = None,
) -> go.Figure:
    """Рисует маршрут денег в деле.

    step — сколько первых переводов показать (None — все), selected — выбранный счёт.
    Заглушка: пустой рисунок с заголовком.
    """
    scheme = t(f"scheme.{case.scheme}", lang)
    return _empty_figure(t("graph.case_title", lang, scheme=scheme, amount=case.amount))


def neighbors_figure(
    analysis: Analysis, account: str, lang: str, hops: int = 1, max_nodes: int = 40
) -> go.Figure:
    """Рисует соседей счёта на расстоянии до hops переводов, не больше max_nodes счетов.

    Заглушка: пустой рисунок с заголовком.
    """
    return _empty_figure(t("graph.neighbors_title", lang, account=account))


def _empty_figure(title: str) -> go.Figure:
    """Создаёт рисунок без осей с одним заголовком."""
    figure = go.Figure()
    figure.update_layout(title=title, xaxis_visible=False, yaxis_visible=False)
    return figure
