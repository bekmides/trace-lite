"""Проверки групп счетов, их графа и вкладки на учебном файле."""

from itertools import combinations
from math import dist
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from trace.graph import group_figure
from trace.groups import find_groups
from trace.i18n import LANGS, t
from trace.load import load_csv
from trace.models import Analysis
from trace.pipeline import analyze

ROOT = Path(__file__).resolve().parents[1]
SIZES = [28, 14, 12, 6, 6, 6, 5, 5, 3, 2]


@pytest.fixture(scope="module")
def analysis() -> Analysis:
    """Один раз разбирает учебный файл."""
    return analyze(load_csv(ROOT / "data" / "transactions.csv").df)


def _screen(analysis: Analysis, lang: str) -> AppTest:
    """Открывает вкладку групп с готовым анализом."""
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30)
    case_id = analysis.cases[0].id if analysis.cases else None
    state = dict(lang=lang, analysis=analysis, section="cases", review_tab="groups", group_id=1,
                 case_id=case_id, account=None, step=0, marks={}, notes={}, neighbor_account=None)
    for key, value in state.items():
        app.session_state[key] = value
    return app.run()


def _texts(app: AppTest) -> str:
    """Собирает разметку и обычный текст экрана."""
    return " ".join([item.proto.body for item in app.get("html")]
                    + [item.value for item in app.markdown])


def test_sizes_and_order(analysis: Analysis) -> None:
    """Размеры известны заранее, первой идёт группа с семью делами."""
    groups = find_groups(analysis)
    assert sorted((len(g.accounts) for g in groups), reverse=True) == SIZES
    assert len(groups[0].case_ids) == 7
    assert [g.id for g in groups] == list(range(1, len(groups) + 1))
    order = [(-len(g.case_ids), -len(g.accounts), g.accounts[0]) for g in groups]
    assert order == sorted(order)


def test_cases_stay_whole(analysis: Analysis) -> None:
    """Каждое дело целиком лежит в одной группе, общие счета и итоги верны."""
    groups = find_groups(analysis)
    assert len(analysis.cases) == 20
    assert sorted(i for g in groups for i in g.case_ids) == sorted(c.id for c in analysis.cases)
    rows = analysis.df.set_index("transaction_id")
    for group in groups:
        cases = [case for case in analysis.cases if case.id in group.case_ids]
        members = []
        for case in cases:
            assert set(case.tx_ids) <= set(group.tx_ids)
            part = rows.loc[case.tx_ids]
            members.append(set(part.sender_account) | set(part.receiver_account))
        assert set.union(*members) == set(group.accounts)
        assert group.shared == [a for a in group.accounts if sum(a in m for m in members) > 1]
        assert bool(group.shared) == (len(cases) > 1)
        assert set(group.tx_ids) == {tx_id for case in cases for tx_id in case.tx_ids}
        assert len(group.tx_ids) == len(set(group.tx_ids))
        assert group.amount == rows.loc[group.tx_ids, "amount"].sum()
        assert group.score == max(case.score for case in cases)


def test_shuffled_rows(analysis: Analysis) -> None:
    """Порядок строк не меняет ни группы, ни граф."""
    mixed = analyze(analysis.df.sample(frac=1, random_state=7).reset_index(drop=True))
    groups = find_groups(analysis)
    assert find_groups(mixed) == groups
    for group in groups:
        assert group_figure(mixed, group, "ru") == group_figure(analysis, group, "ru")


@pytest.mark.parametrize("lang", LANGS)
def test_figure(analysis: Analysis, lang: str) -> None:
    """Узлы не накладываются, стрелки направлены верно, общие счета обведены толще."""
    rows = analysis.df.set_index("transaction_id")
    levels = analysis.account_scores.set_index("account").level
    for group in find_groups(analysis):
        fig = group_figure(analysis, group, lang)
        nodes, widths = {}, {}
        for series in (s for s in fig.data if s.mode == "markers+text"):
            for a, x, y, width in zip(series.text or (), series.x, series.y,
                                      series.marker.line.width or ()):
                nodes[a], widths[a] = (x, y), width
                assert series.name == t(f"level.{levels[a]}", lang)
        assert set(nodes) == set(group.accounts)
        assert all(dist(p, q) > 72 for p, q in combinations(nodes.values(), 2))
        assert {a for a, width in widths.items() if width == 4} == set(group.shared)
        lines = {tuple(s.customdata[0]): s for s in fig.data if s.mode == "lines+markers"}
        part = rows.loc[group.tx_ids]
        assert set(lines) == set(zip(part.sender_account, part.receiver_account))
        for (_, receiver), line in lines.items():
            tips = list(zip(line.x, line.y))[-2:]
            assert dist(tips[1], nodes[receiver]) < 40
            assert all(dist(tip, node) > 36 for tip in tips for node in nodes.values())


@pytest.mark.parametrize("lang", LANGS)
def test_screen(analysis: Analysis, lang: str) -> None:
    """Выбор группы переживает смену языка, кнопка открывает нужное дело."""
    group = find_groups(analysis)[1]
    app = _screen(analysis, lang)
    assert app.button(key="view_groups").label == t("review.groups", lang)
    app.button(key=f"group_{group.id}").click().run()
    other = next(code for code in LANGS if code != lang)
    app.button(key=f"lang_{other}").click().run()
    assert not app.exception
    assert app.session_state.group_id == group.id
    shown = _texts(app)
    assert t("graph.group_title", other, id=group.id) in shown
    assert t("groups.note", other) in shown
    assert all(account in shown for account in group.shared)
    app.button(key=f"group_case_{group.case_ids[-1]}").click().run()
    assert not app.exception
    assert app.session_state.review_tab == "cases"
    assert app.session_state.case_id == group.case_ids[-1]


@pytest.mark.parametrize("lang", LANGS)
def test_no_cases(analysis: Analysis, lang: str) -> None:
    """Без дел вкладка объясняет, почему групп нет."""
    empty = analyze(analysis.df.head(1).reset_index(drop=True))
    assert not empty.cases and find_groups(empty) == []
    app = _screen(empty, lang)
    assert not app.exception
    assert t("groups.empty", lang) in _texts(app)
