"""Проверки маршрутов и окрестностей на вымышленных переводах."""

import os
import re
from datetime import datetime, timedelta
from itertools import combinations
from math import dist
from pathlib import Path
from time import perf_counter

import pandas as pd
import plotly.graph_objects as go
import pytest
from streamlit.testing.v1 import AppTest

from trace import pipeline
from trace.config import DEFAULT, Config
from trace.graph import case_figure, neighbors_figure
from trace.i18n import LANGS, catalog, money, t
from trace.load import load_csv
from trace.models import LEVELS, SCHEMES, Analysis, Case, Msg
from ui.review_tables import column_widths, reasons, row_height

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE_SCORE = 90
# Индексы начала, ролей и рёбер относятся только к вымышленным счетам примера.
EXAMPLES = {
    "chain": (1, "source middle middle middle cashout", [(0, 1), (1, 2), (2, 3), (3, 4)]),
    "cycle": (2, "middle middle source middle", [(0, 1), (1, 2), (2, 3), (3, 0)]),
    "split": (1, "source splitter middle middle middle collector",
              [(0, 1), (1, 2), (1, 3), (1, 4), (2, 5), (3, 5), (4, 5)]),
    "collector": (4, "sender sender sender sender collector receiver",
                  [(0, 4), (1, 4), (2, 4), (3, 4), (4, 5)]),
    "night": (0, "sender receiver receiver receiver receiver", [(0, i) for i in range(1, 5)]),
    "struct": (0, "sender receiver", [(0, 1)] * 5),
    "travel": (0, "sender receiver receiver", [(0, 1), (0, 2)]),
}


def _example(scheme: str, monkeypatch: pytest.MonkeyPatch) -> Analysis:
    """Передаёт в настоящий конвейер одно дело вместо заглушки поиска."""
    start, roles, pairs = EXAMPLES[scheme]
    accounts = [f"ACC{9010 + i:04}" for i in range(len(roles.split()))]
    cities = [key.removeprefix("city.") for key in catalog("ru") if key.startswith("city.")]
    first = datetime(2031, 2, 3, 1 if scheme == "night" else 12, 5)
    data = pd.DataFrame([
        dict(transaction_id=f"DEMO-{i + 1}", timestamp=first + timedelta(minutes=7 * i),
             sender_account=accounts[a], receiver_account=accounts[b],
             amount=126500 - i * 1700, channel=("card", "web", "mobile", "atm")[i % 4],
             city=cities[i % len(cities)], sender_account_age_days=30)
        for i, (a, b) in enumerate(pairs)
    ])
    case = Case(1, scheme, data.transaction_id.tolist(), accounts[start],
                dict(zip(accounts, roles.split())), [Msg("graph.hint")], Msg("graph.hint"),
                EXAMPLE_SCORE, int(data.amount.iloc[0]), first)

    def find_cases(df: pd.DataFrame, cfg: Config) -> list[Case]:
        """Возвращает искусственное дело независимо от готовности правил."""
        return [case]

    monkeypatch.setattr(pipeline, "find_cases", find_cases)
    return pipeline.analyze(data.iloc[::-1])


def _nodes(fig: go.Figure) -> dict[str, tuple[float, float]]:
    """Собирает полные номера и центры всех подписанных узлов."""
    return {a: (x, y) for trace in fig.data if trace.mode == "markers+text"
            for a, x, y in zip(trace.text, trace.x, trace.y)}


def _arrows(fig: go.Figure) -> dict[tuple[str, str], go.Scatter]:
    """Собирает линии графа соседей по паре отправитель и получатель."""
    lines = [s for s in fig.data if s.mode == "lines+markers"]
    arrows = {tuple(s.customdata[0]): s for s in lines}
    assert len(arrows) == len(lines)
    return arrows


def _check_arrows(fig: go.Figure) -> None:
    """Проверяет, что остриё у получателя и ни один узел не закрывает наконечник."""
    nodes = _nodes(fig)
    for (sender, receiver), line in _arrows(fig).items():
        tail, tip = list(zip(line.x, line.y))[-2:]
        assert line.marker.symbol == "arrow" and line.marker.angleref == "previous"
        assert line.marker.size[-1] > 0 and not any(line.marker.size[:-1])
        assert dist(tip, nodes[receiver]) < dist(tail, nodes[receiver])
        assert dist(tip, nodes[receiver]) < 40
        assert all(dist(p, q) > 36 for p in (tail, tip) for q in nodes.values()), (sender, receiver)


def _check_spacing(fig: go.Figure) -> None:
    """Проверяет зазоры между узлами и подписями с запасом на ширину букв."""
    boxes = [(x, y, 40, 40, a) for a, (x, y) in _nodes(fig).items()]
    for ann in fig.layout.annotations:
        lines = re.sub(r"</?b>", "", ann.text).split("<br>")
        boxes.append((ann.x, ann.y, 4.2 * max(map(len, lines)), 9 * len(lines), ann.text))
    left, right = fig.layout.xaxis.range
    bottom, top = fig.layout.yaxis.range
    for x, y, w, h, label in boxes:
        assert left <= x - w and x + w <= right, label
        assert bottom <= y - h and y + h <= top, label
    for (x, y, w, h, a), (u, v, s, r, b) in combinations(boxes, 2):
        assert abs(x - u) >= w + s or abs(y - v) >= h + r, (a, b)


def _check_layout(scheme: str, case: Case, nodes: dict[str, tuple[float, float]]) -> None:
    """Проверяет ориентацию и порядок узлов каждой схемы."""
    xs, ys = zip(*(nodes[a] for a in case.roles))
    if scheme == "chain":
        assert list(xs) == sorted(set(xs)) and len(set(ys)) == 1
    elif scheme == "cycle":
        assert nodes[case.start_account][1] == max(ys)
        assert len({round(dist(p, (0, 0))) for p in nodes.values()}) == 1
    elif scheme == "split":
        assert xs[0] < xs[1] < xs[2] == xs[3] == xs[4] < xs[5]
        assert len(set(ys[2:5])) == 3
    elif scheme == "collector":
        assert max(xs[:4]) < xs[4] < xs[5]
        assert xs[0] == xs[3] > xs[1] == xs[2]
    else:
        assert xs[0] < xs[1] and len(set(xs[1:])) == 1
        assert len(set(ys[1:])) == len(xs) - 1


@pytest.mark.parametrize("scheme", SCHEMES)
@pytest.mark.parametrize("lang", LANGS)
def test_case(scheme: str, lang: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """Проверяет все подписи и геометрию, по запросу сохраняет автономный HTML."""
    analysis = _example(scheme, monkeypatch)
    case = analysis.cases[0]
    fig = case_figure(analysis, case, lang)
    nodes = _nodes(fig)
    assert set(nodes) == set(case.roles)
    _check_layout(scheme, case, nodes)
    _check_spacing(fig)
    labels = [ann.text for ann in fig.layout.annotations]
    assert all(t(f"role.{role}", lang).replace(", ", ",<br>") in labels for role in case.roles.values())
    assert any(t("graph.start_here", lang) in label for label in labels)
    assert len(fig.data) == len(case.tx_ids) + 1
    colors = dict(zip(fig.data[-1].text, fig.data[-1].marker.color))
    assert colors.pop(case.start_account) == "#A8430A"
    assert set(colors.values()) == {"#EAF2FC"}
    for line, row in zip(fig.data, analysis.df.iloc[::-1].itertuples()):
        assert line.name == row.transaction_id and line.opacity == 1
        assert row.transaction_id in line.hovertemplate
        assert t(f"graph.channel.{row.channel}", lang) in line.hovertemplate
        assert t(f"city.{row.city}", lang) in line.hovertemplate
        assert str(case.score) in line.hovertemplate
        assert any(money(row.amount, lang) in label for label in labels)
        assert any(row.timestamp.strftime("%H:%M") in label for label in labels)
        assert line.marker.symbol == "arrow" and line.marker.size[-1] > 0
    if scheme == "struct":
        assert len({tuple(line.y) for line in fig.data[:-1]}) == len(case.tx_ids)
    if os.getenv("TRACE_EXPORT_HTML") == "1":
        folder = ROOT / "tmp"
        folder.mkdir(exist_ok=True)
        fig.write_html(folder / f"{scheme}_{lang}.html", config={"displayModeBar": False})


@pytest.mark.parametrize("scheme", SCHEMES)
def test_step(scheme: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """Только первая стрелка активна, выбор счёта не меняет старт."""
    analysis = _example(scheme, monkeypatch)
    case = analysis.cases[0]
    selected = next(a for a in case.roles if a != case.start_account)
    fig = case_figure(analysis, case, "kk", step=1, selected=selected)
    first, *later, nodes = fig.data
    assert first.name == case.tx_ids[0] and first.opacity == 1
    assert all(edge.opacity < first.opacity and edge.line.width < first.line.width for edge in later)
    widths = dict(zip(nodes.text, nodes.marker.line.width))
    assert widths.pop(selected) > max(widths.values())


def test_repeated_receiver(monkeypatch: pytest.MonkeyPatch) -> None:
    """Повторный перевод не закрывает соседние подписи, балл берётся у операции."""
    analysis = _example("night", monkeypatch)
    case = analysis.cases[0]
    first, second = case.tx_ids[:2]
    df = analysis.df
    receiver = df.loc[df.transaction_id == first, "receiver_account"].item()
    mask = df.transaction_id == second
    del case.roles[df.loc[mask, "receiver_account"].item()]
    df.loc[mask, "receiver_account"] = receiver
    scores = analysis.tx_scores
    scores.loc[scores.transaction_id == second, "risk_score"] = DEFAULT.level_medium
    fig = case_figure(analysis, case, "kk", step=2)
    _check_spacing(fig)
    earlier, current, future = fig.data[:3]
    assert earlier.line.width < current.line.width and earlier.opacity == current.opacity
    assert future.opacity < current.opacity
    assert str(DEFAULT.level_medium) in current.hovertemplate


@pytest.mark.parametrize("lang", LANGS)
def test_neighbors(lang: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """Проверяет глубину, ограничение, легенду, направления и толщины."""
    analysis = _example("split", monkeypatch)
    a, hub, b, c, d, end = analysis.cases[0].roles
    analysis.account_scores.loc[analysis.account_scores.account == d, ["risk_score", "level"]] = [
        EXAMPLE_SCORE + 1, "high"]
    extra = analysis.df.iloc[0].to_dict()
    extra.update(transaction_id="DEMO-R", sender_account=b, receiver_account=hub, amount=10000)
    analysis.df.loc[len(analysis.df)] = extra
    one = neighbors_figure(analysis, hub, lang)
    assert set(_nodes(one)) == {a, hub, b, c, d}
    assert {s.name for s in one.data if s.showlegend} == {t(f"level.{k}", lang) for k in LEVELS}
    lines = _arrows(one)
    assert set(lines) == {(a, hub), (hub, b), (b, hub), (hub, c), (hub, d)}
    assert lines[a, hub].line.width == max(s.line.width for s in lines.values())
    assert money(126500, lang) in lines[a, hub].hovertemplate
    assert set(_nodes(neighbors_figure(analysis, hub, lang, 2))) == {a, hub, b, c, d, end}
    small = neighbors_figure(analysis, hub, lang, max_nodes=3)
    assert set(_nodes(small)) == {hub, d, b}
    assert t("graph.shown", lang, shown=3, total=5) in small.layout.title.text
    assert set(_nodes(neighbors_figure(analysis, a, lang, 2, 3))) == {a, hub, d}


@pytest.mark.parametrize("lang", LANGS)
def test_neighbors_direction(lang: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """Встречные переводы идут двумя линиями, у каждой своя сумма и наконечник."""
    analysis = _example("struct", monkeypatch)
    a, b = analysis.cases[0].roles
    extra = analysis.df.iloc[0].to_dict()
    extra.update(transaction_id="DEMO-R", sender_account=b, receiver_account=a, amount=10000)
    total = analysis.df.amount.sum()
    analysis.df.loc[len(analysis.df)] = extra
    fig = neighbors_figure(analysis, a, lang)
    lines = _arrows(fig)
    assert set(lines) == {(a, b), (b, a)}
    for (sender, receiver), count, amount in (((a, b), 5, total), ((b, a), 1, 10000)):
        hover = lines[sender, receiver].hovertemplate
        assert hover == t("neighbors.flow", lang, sender=sender, receiver=receiver,
                          count=count, amount=amount) + "<extra></extra>"
    _check_arrows(fig)
    there, back = (set(zip(lines[p].x, lines[p].y)) for p in ((a, b), (b, a)))
    assert min(dist(p, q) for p in there for q in back) > 20


@pytest.mark.parametrize("hops", [1, 2])
def test_neighbors_speed(hops: int) -> None:
    """Замеряет каждый вызов отдельно для всех счетов из учебного CSV."""
    df = load_csv(ROOT / "data" / "transactions.csv").df
    assert df is not None
    analysis = pipeline.analyze(df)
    accounts = set(df.sender_account) | set(df.receiver_account)
    times = []
    for account in sorted(accounts):
        start = perf_counter()
        fig = neighbors_figure(analysis, account, "kk", hops=hops)
        elapsed = perf_counter() - start
        assert elapsed < 2, (account, elapsed)
        times.append(elapsed)
        nodes = _nodes(fig)
        assert account in nodes and len(nodes) <= 40
        assert all(dist(p, q) > 72 for p, q in combinations(nodes.values(), 2))
        _check_arrows(fig)
    print(f"hops={hops} accounts={len(accounts)} max={max(times):.4f}s")


@pytest.mark.parametrize("lang", LANGS)
def test_neighbors_screen(lang: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """Связи открываются из маршрута, глубина переживает смену языка, выход ведёт назад."""
    analysis = _example("split", monkeypatch)
    case = analysis.cases[0]
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30)
    state = dict(lang=lang, analysis=analysis, section="route", case_id=case.id,
                 account=case.start_account, step=2, marks={}, notes={}, neighbor_account=None)
    for key, value in state.items():
        app.session_state[key] = value
    app.run()
    assert app.button(key="route_neighbors").label == t("review.neighbors", lang)
    app.button(key="route_neighbors").click().run()
    assert app.session_state.neighbor_account == case.start_account
    assert app.radio(key="hops_input").value == 1
    app.radio(key="hops_input").set_value(2).run()
    other = next(code for code in LANGS if code != lang)
    app.button(key=f"lang_{other}").click().run()
    choice = app.radio(key="hops_input")
    assert choice.value == 2
    assert choice.options == [t("neighbors.hops", other, n=n) for n in (1, 2)]
    app.button(key="back_accounts").click().run()
    assert not app.exception
    assert app.button(key="route_neighbors").label == t("review.neighbors", other)
    assert app.session_state.step == 2


@pytest.mark.parametrize("lang", LANGS)
def test_reasons_fit(lang: str) -> None:
    """Высоты строки хватает для самой длинной причины в обеих таблицах."""
    df = load_csv(ROOT / "data" / "transactions.csv").df
    analysis = pipeline.analyze(df)
    for scores, accounts in ((analysis.tx_scores, False), (analysis.account_scores, True)):
        texts = scores.reasons.map(lambda items: reasons(items, lang))
        width = column_widths(lang, accounts)[t("col.reasons", lang)]["width"]
        # Знак занимает в среднем не больше 7 пикселей, строка текста — 18.
        assert row_height(texts, width) >= 18 * texts.str.len().max() * 7 / width
    assert row_height(pd.Series(["—"]), width) == 35


@pytest.mark.parametrize("lang", LANGS)
def test_side_follows_transaction(lang: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """После смены операции список отправляет на экран её счета и сохраняет сторону."""
    analysis = _example("chain", monkeypatch)
    first, second = analysis.df.iloc[0], analysis.df.iloc[1]
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30)
    state = dict(lang=lang, analysis=analysis, section="cases", review_tab="transactions",
                 case_id=1, marks={}, notes={}, risk_filter="all", tx_search="",
                 review_tx=first.transaction_id)
    for key, value in state.items():
        app.session_state[key] = value
    app.run()
    app.selectbox(key="side_input").set_value("receiver").run()
    app.session_state.review_tx = second.transaction_id
    app.run()
    side = app.selectbox(key="side_input")
    label = t("review.side", lang, side=t("col.receiver", lang), account=second.receiver_account)
    assert side.value == "receiver" and side.options[1] == label
    # Без этого признака браузер оставляет подпись прежней операции.
    assert side.proto.set_value and side.proto.raw_value == label
    app.button(key="open_account").click().run()
    assert not app.exception
    assert app.session_state.review_account == second.receiver_account
