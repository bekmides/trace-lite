"""Маршрут дела и окрестность счёта в координатах экрана."""

from __future__ import annotations

from html import escape
from itertools import chain, combinations
from math import ceil, cos, hypot, pi, sin, sqrt

import networkx as nx
import pandas as pd
import plotly.graph_objects as go

from trace.groups import Group
from trace.i18n import catalog, msg, t
from trace.models import LEVELS, Analysis, Case, Msg

Point = tuple[float, float]
Positions = dict[str, Point]

_INK = "#192736"
_BLUE = "#20589F"
_BORDER = "#5F86B8"
_START = "#A8430A"
_PAPER = "#FFFFFF"
_FILLS = {"low": "#EAF2FC", "medium": "#FFE3A3", "high": _START}
_RADIUS = 39
_NEIGHBOR = 72  # Диаметр узла на графе соседей.
_SPACE = 125  # Между центрами узлов группы: круг и место для стрелки с наконечником.
_ROW = 148  # Диаметр узла, две строки подписи и зазор между соседними рядами.


def _canvas(title: str, points: list[Point], legend: bool = False) -> go.Figure:
    """Оставляет место под заголовок и сохраняет масштаб в один пиксель на единицу."""
    xs, ys = zip(*points)
    width = max(840, ceil(max(xs) - min(xs)) + 240)
    height = max(220, ceil(max(ys) - min(ys)) + 175)
    cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2 - 15
    return go.Figure(layout=dict(
        template="none", plot_bgcolor=_PAPER, paper_bgcolor=_PAPER,
        width=width, height=height + 90, autosize=False,
        margin=dict(l=0, r=0, t=90, b=0, autoexpand=False),
        title=dict(text=title, x=0.035, y=1, yanchor="top", pad=dict(t=20), font_size=21),
        font=dict(family="Arial, sans-serif", color=_INK, size=13),
        showlegend=legend, hovermode="closest",
        legend=dict(orientation="h", x=0.5, xanchor="center", y=1, yanchor="bottom",
                    itemsizing="constant", itemclick=False, itemdoubleclick=False),
        xaxis=dict(visible=False, fixedrange=True, range=[cx - width / 2, cx + width / 2]),
        yaxis=dict(visible=False, fixedrange=True, range=[cy - height / 2, cy + height / 2]),
    ))


def _column(accounts: list[str], x: float, graph: nx.MultiDiGraph, arc: bool = False) -> Positions:
    """Оставляет место для подписей повторных переводов в одном столбце."""
    heights = []
    for a in accounts:
        pairs = chain(graph.succ[a].values(), graph.pred[a].values())
        heights.append(max(map(len, pairs), default=1) * _ROW)
    top = sum(heights) / 2
    positions = {}
    for a, height in zip(accounts, heights):
        positions[a] = x, top - height / 2
        top -= height
    if arc:
        extent = max((abs(y) for _, y in positions.values()), default=0) or 1
        positions = {a: (x + 90 * (y / extent) ** 2, y) for a, (_, y) in positions.items()}
    return positions


def _positions(graph: nx.MultiDiGraph, case: Case, gap: int) -> Positions:
    """Раскладывает счета в порядке переводов, независимо от порядка ролей."""
    accounts = list(graph)
    if case.scheme == "cycle":
        first = accounts.index(case.start_account)
        accounts = accounts[first:] + accounts[:first]
        angle = 2 * pi / len(accounts)
        # Над двумя наклонными подписями должно остаться место для отметки старта.
        radius = (gap + 98) / (2 * sin(angle / 2))
        return {a: (radius * sin(i * angle), radius * cos(i * angle))
                for i, a in enumerate(accounts)}
    if case.scheme == "split":
        positions = {}
        for i, layer in enumerate(nx.topological_generations(graph)):
            positions.update(_column(layer, i * gap, graph))
        return positions
    if case.scheme == "collector":
        hub = max(accounts, key=lambda a: (case.roles[a] == "collector", graph.in_degree(a)))
        senders = [a for a in accounts if graph.has_edge(a, hub)]
        other = [a for a in accounts if a != hub and a not in senders]
        return (_column(senders, 0, graph, arc=True) | {hub: (gap + 140, 0)}
                | _column(other, 2 * gap + 140, graph))
    if case.scheme == "struct":
        return {accounts[0]: (0, 0), accounts[1]: (3 * gap, 0)}
    if case.scheme in ("night", "travel"):
        return {accounts[0]: (0, 0)} | _column(accounts[1:], 2 * gap, graph)
    return {a: (i * gap, 0) for i, a in enumerate(accounts)}


def _path(start: Point, end: Point, bend: float, cycle: bool) -> list[Point]:
    """Строит дугу с заданным прогибом и обрезает её по границам кругов."""
    x, y = start
    dx, dy = end[0] - x, end[1] - y
    points = []
    for i in range(1, 64):
        u = i / 64
        v = u if cycle else u * u * (3 - 2 * u)
        offset = 4 * u * (1 - u) * bend
        px, py = x + dx * u, y + dy * v
        if abs(dx) < 1:
            px += offset
        else:
            py += offset
        if min(hypot(px - x, py - y), hypot(px - end[0], py - end[1])) > _RADIUS + 2:
            points.append((px, py))
    return points


def _routes(graph: nx.MultiDiGraph, case: Case, positions: Positions) -> dict[str, list[Point]]:
    """Разводит повторные переводы одной пары по отдельным дугам."""
    paths = {}
    for a, b in dict.fromkeys(graph.edges()):
        pair = graph[a][b]
        for i, tx_id in enumerate(pair):
            lane = i - (len(pair) - 1) / 2
            bend = lane * _ROW / 2
            if case.scheme == "struct":
                # При нечётном числе операций средняя линия тоже должна быть дугой.
                bend = lane * 85 if lane else 26
            elif case.scheme == "cycle" and len(graph) == 2:
                bend = 155 if a == case.start_account else -155
            paths[tx_id] = _path(positions[a], positions[b], bend, case.scheme == "cycle")
    return paths


def _tooltip(row: pd.Series, lang: str) -> str:
    """Подставляет балл операции из анализа и переводит известные каналы."""
    key = f"graph.channel.{row.channel}"
    channel = t(key, lang) if key in catalog(lang) else escape(str(row.channel))
    return msg(Msg("graph.transfer", dict(
        tx_id=escape(str(row.name)), channel=channel, city=escape(str(row.city)),
        score=row.risk_score,
    )), lang)


def _transfer(fig: go.Figure, path: list[Point], row: pd.Series, lang: str,
              current: bool, future: bool) -> None:
    """Добавляет линию с наконечником и подписи суммы и времени."""
    x, y = zip(*path)
    color, width = (_BLUE, 4) if current else (_BORDER, 2)
    opacity = 0.32 if future else 1
    hover = _tooltip(row, lang)
    fig.add_scatter(
        x=x, y=y, mode="lines+markers", name=str(row.name), opacity=opacity,
        line=dict(color=color, width=width),
        marker=dict(symbol="arrow", angleref="previous", color=color,
                    size=[0] * (len(path) - 1) + [15 if current else 12]),
        hovertemplate=hover + "<extra></extra>",
    )
    mx, my = path[len(path) // 2]
    amount = t("graph.amount", lang, amount=row.amount)
    time = t("graph.time", lang, time=pd.Timestamp(row.timestamp))
    style = dict(showarrow=False, x=mx, opacity=opacity, hovertext=hover, bgcolor=_PAPER)
    ink = _BLUE if current else _INK
    if abs(y[-1] - y[0]) < 1:
        fig.add_annotation(**style, y=my + 17, text=f"<b>{amount}</b>", font_color=ink)
        fig.add_annotation(**style, y=my - 17, text=time, font_color=ink)
    else:
        fig.add_annotation(**style, y=my, text=f"<b>{amount}</b><br>{time}", font_color=ink)


def _accounts(fig: go.Figure, case: Case, positions: Positions, lang: str,
              selected: str | None) -> None:
    """Подписывает роли и выделяет выбранный счёт независимо от стартового."""
    start = case.start_account
    x, y = zip(*positions.values())
    outlines = [_BLUE if a == selected else (_START if a == start else _BORDER) for a in positions]
    widths = [4 if a == selected else 2 for a in positions]
    fills = [_START if a == start else _FILLS["low"] for a in positions]
    fig.add_scatter(
        x=x, y=y, mode="markers+text", text=list(positions), customdata=list(positions),
        textfont=dict(color=[_PAPER if a == start else _INK for a in positions], size=13),
        marker=dict(size=2 * _RADIUS, color=fills, line=dict(color=outlines, width=widths)),
        hoverinfo="skip",
    )
    for a, (px, py) in positions.items():
        role = t(f"role.{case.roles[a]}", lang).replace(", ", ",<br>")
        extra = 9 * role.count("<br>")
        fig.add_annotation(x=px, y=py - 56 - extra, text=role, showarrow=False, bgcolor=_PAPER)
        if a == start:
            label = t("graph.start_here", lang)
            fig.add_annotation(x=px, y=py - 77 - 2 * extra, text=f"<b>{label}</b>", showarrow=False,
                               font_color=_START, bgcolor=_PAPER)


def case_figure(
    analysis: Analysis, case: Case, lang: str, step: int | None = None, selected: str | None = None,
) -> go.Figure:
    """Рисует дело в порядке tx_ids. Шаги начинаются с единицы, None показывает всё."""
    rows = analysis.df.set_index("transaction_id").loc[case.tx_ids].copy()
    rows["risk_score"] = analysis.tx_scores.set_index("transaction_id")["risk_score"]
    graph = nx.MultiDiGraph()
    graph.add_edges_from(zip(rows.sender_account, rows.receiver_account, rows.index))
    graph.add_nodes_from(case.roles)
    gap = max(206, 110 + 8 * len(t("graph.amount", lang, amount=rows.amount.max())))
    positions = _positions(graph, case, gap)
    paths = _routes(graph, case, positions)
    scheme = t(f"scheme.{case.scheme}", lang)
    title = t("graph.case_title", lang, scheme=scheme, amount=case.amount)
    hint = t("graph.hint", lang)
    fig = _canvas(f"<b>{title}</b><br><span style='font-size:14px'>{hint}</span>",
                  list(positions.values()) + [p for path in paths.values() for p in path])
    for i, (tx_id, row) in enumerate(rows.iterrows(), 1):
        _transfer(fig, paths[tx_id], row, lang, i == step, step is not None and i > step)
    _accounts(fig, case, positions, lang, selected)
    return fig


def _flow_graph(df: pd.DataFrame) -> nx.Graph:
    """Складывает переводы каждой пары счетов отдельно по направлениям."""
    graph = nx.Graph()
    for a, b, amount in zip(df.sender_account, df.receiver_account, df.amount):
        if not graph.has_edge(a, b):
            graph.add_edge(a, b, amount=0, flows={})
        edge = graph[a][b]
        edge["amount"] += amount
        flow = edge["flows"].setdefault((a, b), dict(amount=0, count=0))
        flow["amount"] += amount
        flow["count"] += 1
    return graph


def _add_risk(graph: nx.Graph, analysis: Analysis) -> None:
    """Переносит на узлы готовые баллы и уровни счетов."""
    for row in analysis.account_scores.itertuples(index=False):
        if row.account in graph:
            graph.nodes[row.account].update(score=row.risk_score, level=row.level)


def _neighborhood(analysis: Analysis, account: str, hops: int) -> nx.Graph:
    """Находит соседей на заданной глубине, храня суммы пары по направлениям."""
    graph = _flow_graph(analysis.df)
    graph.add_node(account)
    distances = nx.single_source_shortest_path_length(graph, account, cutoff=hops)
    graph = graph.subgraph(distances).copy()
    nx.set_node_attributes(graph, distances, "hop")
    _add_risk(graph, analysis)
    return graph


def _limit(graph: nx.Graph, account: str, limit: int) -> nx.Graph:
    """Сначала берёт больший риск, при равенстве — оборот. Сохраняет путь к центру."""
    if len(graph) <= limit:
        return graph
    turnover = dict(graph.degree(weight="amount"))
    order = sorted(graph, key=lambda a: (-graph.nodes[a]["score"], -turnover[a], a))
    keep = {account}
    for a in order:
        if len(keep) == limit:
            break
        if a in keep:
            continue
        if graph.nodes[a]["hop"] == 2:
            bridges = graph[account].keys() & graph[a].keys()
            if keep.intersection(bridges):
                keep.add(a)
                continue
            if len(keep) + 2 > limit:
                continue
            keep.add(max(bridges, key=lambda b: (graph[a][b]["amount"], turnover[b], b)))
        keep.add(a)
    return graph.subgraph(keep)


def _rings(graph: nx.Graph, account: str) -> Positions:
    """Размещает соседей по глубине, добавляя кольца для больших групп."""
    positions = {account: (0, 0)}
    radius = 0
    for hop in (1, 2):
        group = sorted(a for a in graph if graph.nodes[a]["hop"] == hop)
        while group:
            # На окружности оставляем каждому счёту 72 пикселя и зазор в 28 для наконечника.
            count = ceil(len(group) / ceil(len(group) / 24))
            radius = max(radius + 145, ceil(count * 100 / (2 * pi)))
            ring, group = group[:count], group[count:]
            angle = 2 * pi / len(ring)
            for i, a in enumerate(ring):
                theta = angle * i + radius / 100
                positions[a] = radius * sin(theta), radius * cos(theta)
    return positions


def _arrow(start: Point, end: Point, shift: float, head: float) -> list[Point]:
    """Ведёт линию между границами кругов, сдвигая её вправо по ходу денег."""
    (x, y), (u, v) = start, end
    length = hypot(u - x, v - y)
    dx, dy = (u - x) / length, (v - y) / length
    # Сдвинутая линия пересекает круг ближе к его центру, чем прямая между центрами.
    edge = sqrt((_NEIGHBOR / 2 + 2) ** 2 - shift ** 2)
    # Промежуточные точки нужны для подсказки, последний отрезок вмещает наконечник.
    inner = max(length - 2 * edge - head, 0)
    count = ceil(inner / 20)
    stops = [edge + inner * i / count for i in range(count)] if count else []
    stops += [length - edge - head, length - edge]
    return [(x + dx * s + dy * shift, y + dy * s - dx * shift) for s in stops]


def _connections(fig: go.Figure, graph: nx.Graph, positions: Positions, lang: str) -> None:
    """Рисует стрелку на каждое направление, толщина показывает его сумму."""
    flows = {pair: flow for a, b, edge in graph.edges(data=True) if a != b
             for pair, flow in edge["flows"].items()}
    largest = max((flow["amount"] for flow in flows.values()), default=1)
    for (a, b), flow in flows.items():
        width = 1 + 3 * sqrt(flow["amount"] / largest)
        head = 14 + 2 * width
        shift = 11 if (b, a) in flows else 0
        x, y = zip(*_arrow(positions[a], positions[b], shift, head))
        hover = t("neighbors.flow", lang, sender=escape(str(a)), receiver=escape(str(b)), **flow)
        fig.add_scatter(
            x=x, y=y, mode="lines+markers", showlegend=False, customdata=[(a, b)] * len(x),
            line=dict(color=_BORDER, width=width), opacity=0.9,
            marker=dict(symbol="arrow", angleref="previous", color=_BLUE,
                        size=[0] * (len(x) - 1) + [head], line_width=0),
            hovertemplate=hover + "<extra></extra>",
        )


def _risk_nodes(fig: go.Figure, graph: nx.Graph, positions: Positions, lang: str,
                bold: set[str]) -> None:
    """Рисует серию на каждый уровень риска, счета из bold обводит толстой линией."""
    for level in LEVELS:
        name = t(f"level.{level}", lang)
        accounts = [a for a in positions if graph.nodes[a]["level"] == level]
        hover = [t("graph.account", lang, account=a, level=name, score=graph.nodes[a]["score"])
                 for a in accounts]
        x, y = zip(*(positions[a] for a in accounts)) if accounts else ([None], [None])
        fig.add_scatter(
            x=x, y=y, mode="markers+text", name=name, showlegend=True,
            text=accounts, customdata=accounts, hovertext=hover,
            hovertemplate="%{hovertext}<extra></extra>",
            textfont=dict(color=_PAPER if level == "high" else _INK, size=12),
            marker=dict(size=_NEIGHBOR, color=_FILLS[level], line=dict(
                color=_BLUE, width=[4 if a in bold else 1 for a in accounts])),
        )


def neighbors_figure(
    analysis: Analysis, account: str, lang: str, hops: int = 1, max_nodes: int = 40,
) -> go.Figure:
    """Показывает ближайшие связи счёта за один или два шага."""
    if hops not in (1, 2) or max_nodes < 1:
        raise ValueError((hops, max_nodes))
    graph = _neighborhood(analysis, account, hops)
    visible = _limit(graph, account, max_nodes)
    positions = _rings(visible, account)
    title = t("graph.neighbors_title", lang, account=account)
    if len(visible) < len(graph):
        title += " · " + t("graph.shown", lang, shown=len(visible), total=len(graph))
    fig = _canvas(f"<b>{title}</b>", list(positions.values()), legend=True)
    # Экран заменяет заголовок своим и берёт отсюда, сколько счетов поместилось.
    fig.update_layout(meta=dict(shown=len(visible), total=len(graph)))
    _connections(fig, visible, positions, lang)
    _risk_nodes(fig, visible, positions, lang, {account})
    return fig


def _spread(positions: Positions) -> Positions:
    """Раздвигает слишком близкие узлы, пока между всеми не появится зазор."""
    points = dict(positions)
    # Предел нужен, чтобы экран не завис на очень большой группе.
    for _ in range(200):
        moved = False
        for a, b in combinations(points, 2):
            (x, y), (u, v) = points[a], points[b]
            length = hypot(u - x, v - y)
            if length >= _SPACE:
                continue
            # Совпавшие узлы расходятся по горизонтали, лишний пиксель гасит округление.
            dx, dy = ((u - x) / length, (v - y) / length) if length else (1, 0)
            push = (_SPACE - length) / 2 + 1
            points[a] = x - dx * push, y - dy * push
            points[b] = u + dx * push, v + dy * push
            moved = True
        if not moved:
            return points
    # Если предела не хватило, зазор даёт общее увеличение.
    closest = min(hypot(p[0] - q[0], p[1] - q[1]) for p, q in combinations(points.values(), 2))
    scale = max(1, _SPACE / max(closest, 1))
    return {a: (x * scale, y * scale) for a, (x, y) in points.items()}


def _covered(graph: nx.Graph, positions: Positions) -> int:
    """Считает, сколько раз линия перевода проходит под чужим узлом."""
    count = 0
    for a, b in graph.edges:
        (x, y), (u, v) = positions[a], positions[b]
        dx, dy = u - x, v - y
        for other, (p, q) in positions.items():
            if other in (a, b) or a == b:
                continue
            share = min(1, max(0, ((p - x) * dx + (q - y) * dy) / (dx * dx + dy * dy)))
            count += hypot(x + share * dx - p, y + share * dy - q) < _NEIGHBOR / 2 + 3
    return count


def _crossings(graph: nx.Graph, positions: Positions) -> int:
    """Считает пересечения линий, у которых нет общего счёта."""
    def side(a: str, b: str, c: str) -> bool:
        """Показывает, с какой стороны от линии ab лежит узел c."""
        (x, y), (u, v), (p, q) = positions[a], positions[b], positions[c]
        return (u - x) * (q - y) > (v - y) * (p - x)

    return sum(side(a, b, c) != side(a, b, d) and side(c, d, a) != side(c, d, b)
               for (a, b), (c, d) in combinations(graph.edges, 2) if len({a, b, c, d}) == 4)


def _group_positions(graph: nx.Graph) -> Positions:
    """Выбирает самую понятную из нескольких раскладок с постоянными начальными числами."""
    best: tuple[tuple[int, int], Positions] | None = None
    # Большую группу раскладываем реже: проверка линий на ней заметно дольше.
    for seed in range(max(1, min(40, 1200 // len(graph)))):
        layout = nx.spring_layout(graph, seed=seed, weight=None, iterations=400,
                                  scale=_SPACE * sqrt(len(graph)) / 1.2)
        positions = _spread({a: (float(x), float(y)) for a, (x, y) in layout.items()})
        rank = _covered(graph, positions), _crossings(graph, positions)
        if best is None or rank < best[0]:
            best = rank, positions
        if rank == (0, 0):
            break
    return best[1]


def group_figure(analysis: Analysis, group: Group, lang: str) -> go.Figure:
    """Показывает переводы из дел группы, общие счета выделены толстой обводкой."""
    df = analysis.df
    flows = _flow_graph(df[df.transaction_id.isin(group.tx_ids)])
    # Порядок узлов и линий влияет на раскладку, поэтому не зависит от порядка строк.
    graph = nx.Graph()
    graph.add_nodes_from(group.accounts)
    graph.add_edges_from((a, b, flows.edges[a, b]) for a, b in sorted(tuple(sorted(e)) for e in flows.edges))
    _add_risk(graph, analysis)
    positions = _group_positions(graph)
    title = t("graph.group_title", lang, id=group.id)
    fig = _canvas(f"<b>{title}</b>", list(positions.values()), legend=True)
    # Поля уже, чем у маршрута: сбоку от узлов нет подписей. Легенда видна без прокрутки.
    left, right = fig.layout.xaxis.range
    trim = min(65, (fig.layout.width - 840) / 2)
    fig.update_layout(width=fig.layout.width - 2 * trim, xaxis_range=[left + trim, right - trim],
                      legend=dict(x=0, xanchor="left"))
    _connections(fig, graph, positions, lang)
    _risk_nodes(fig, graph, positions, lang, set(group.shared))
    return fig
