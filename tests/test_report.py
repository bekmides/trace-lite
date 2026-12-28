"""Проверки автономного отчёта по делу на двух языках."""

import csv
import re
from base64 import b64decode
from codecs import BOM_UTF8
from dataclasses import replace
from datetime import date
from html import escape
from io import StringIO
from pathlib import Path
from xml.etree import ElementTree

import pytest

from trace.i18n import LANGS, city, money, msg, t
from trace.load import load_csv
from trace.models import Analysis, Case, Msg
from trace.pipeline import analyze
from trace.report import case_csv, case_html


@pytest.fixture(scope="module")
def analysis() -> Analysis:
    """Выполняет анализ учебного файла один раз."""
    source = load_csv(Path(__file__).resolve().parents[1] / "data" / "transactions.csv")
    assert source.df is not None
    result = analyze(source.df)
    assert len(result.cases) == 20
    scores = result.tx_scores.sample(frac=1, random_state=1)
    return replace(result, df=result.df.iloc[::-1], tx_scores=scores)


def _check_graph(page: str, case: Case, lang: str) -> None:
    """Проверяет автономность и все узлы и стрелки печатного графа."""
    assert "@media print" in page and "@page" in page
    assert not re.search(r"<script|https?://|<[^>]+\bsrc=", page, re.I)
    svg = ElementTree.fromstring(page[page.index("<svg"):page.index("</svg>") + 6])
    assert [node.text for node in svg.findall("polyline/title")] == case.tx_ids
    assert all(edge.get("marker-end") == "url(#arrow)" for edge in svg.findall("polyline"))
    labels = {node.text for node in svg.findall("text")}
    assert set(case.roles) <= labels
    assert t("graph.start_here", lang) in labels


def _check_csv(analysis: Analysis, case: Case, lang: str, page: str) -> str:
    """Сверяет скачиваемый файл, встроенный CSV и видимые баллы с анализом."""
    data = case_csv(analysis, case, lang)
    match = re.search(r'base64,([^"]+)"', page)
    assert match and b64decode(match[1]) == data
    assert data.startswith(BOM_UTF8)
    text = data.decode("utf-8-sig")
    rows = list(csv.DictReader(StringIO(text)))
    scores = analysis.tx_scores.set_index("transaction_id")
    source = analysis.df.set_index("transaction_id")
    assert [row[t("col.id", lang)] for row in rows] == case.tx_ids
    for tx_id, row in zip(case.tx_ids, rows, strict=True):
        score = scores.loc[tx_id]
        assert int(row[t("col.score", lang)]) == score.risk_score
        assert row[t("col.city", lang)] == city(source.at[tx_id, "city"], lang)
        assert row[t("col.amount", lang)] == money(source.at[tx_id, "amount"], lang)
        reasons = row[t("col.reasons", lang)]
        assert all(msg(reason, lang) in reasons for reason in score.reasons)
        cells = page.split(f"<td>{tx_id}</td>")[1].split("</tr>")[0]
        assert cells.endswith(f'>{score.risk_score}</td>')
    return text


def _check_kazakh(analysis: Analysis, case: Case, text: str) -> None:
    """Ищет русские заголовки, объяснения и подписи в обеих выгрузках."""
    keys = ["cases.why", "cases.ordinary", "cases.rows", "cases.start", "graph.hint",
            "graph.start_here", "route.accounts", "route.note", "report.disclaimer",
            "col.reasons", "col.datetime", "col.city", "col.from", "col.to", "col.amount",
            "col.account", "col.role", "col.received", "col.sent", f"scheme.{case.scheme}"]
    keys.extend(f"role.{role}" for role in case.roles.values())
    keys.extend(f"level.{level}" for level in ("low", "medium", "high"))
    phrases = [t(key, "ru") for key in keys]
    phrases.append(t("report.created", "ru", day=date.today()))
    reasons = [case.innocent, *case.reasons]
    for items in analysis.tx_scores.set_index("transaction_id").loc[case.tx_ids, "reasons"]:
        reasons.extend(items)
    phrases.extend(msg(reason, "ru") for reason in reasons)
    for phrase in phrases:
        assert phrase not in text


@pytest.mark.parametrize("lang", LANGS)
@pytest.mark.parametrize("index", range(20))
def test_case_report(analysis: Analysis, lang: str, index: int) -> None:
    """Проверяет отчёт каждого дела независимо от порядка исходных строк."""
    case = analysis.cases[index]
    page = case_html(analysis, case, "A & B", lang).decode("utf-8")
    assert f'<html lang="{lang}">' in page
    assert t(f"scheme.{case.scheme}", lang) in page
    assert t("cases.score", lang, score=case.score) in page
    scores = analysis.tx_scores.set_index("transaction_id").loc[case.tx_ids]
    level = scores.loc[scores.risk_score == case.score, "level"].iloc[0]
    assert t(f"level.{level}", lang) in page
    assert money(case.amount, lang) in page
    assert all(escape(msg(reason, lang)) in page for reason in case.reasons)
    assert escape(msg(case.innocent, lang)) in page
    assert t("report.created", lang, day=date.today()) in page
    assert t("report.disclaimer", lang) in page
    assert t("route.note", lang) in page and "A &amp; B" in page
    assert f"<b>{case.start_account}</b>" in page
    for account, role in case.roles.items():
        assert f"<td>{account}</td><td>{t(f'role.{role}', lang)}</td>" in page
    _check_graph(page, case, lang)
    text = _check_csv(analysis, case, lang, page)
    if lang == "kk":
        _check_kazakh(analysis, case, page + text)


def test_supplied_scores(analysis: Analysis) -> None:
    """Проверяет независимый вывод сохранённого балла дела и изменённого балла операции."""
    case = next(item for item in analysis.cases if len(item.tx_ids) == 1)
    scores = analysis.tx_scores.copy()
    mask = scores.transaction_id == case.tx_ids[0]
    scores.loc[mask, ["risk_score", "level"]] = [13, "low"]
    scores.at[scores.index[mask][0], "reasons"] = [Msg("reason.none")]
    modified = replace(analysis, tx_scores=scores)
    page = case_html(modified, case, "", "ru").decode()
    assert t("cases.score", "ru", score=case.score) in page
    assert t("level.high", "ru") in page
    _check_csv(modified, case, "ru", page)


@pytest.mark.parametrize("lang", LANGS)
def test_untrusted_input(analysis: Analysis, lang: str) -> None:
    """Проверяет экранирование заметки, неизвестного канала и формул из входного CSV."""
    note = '<script>alert("x")</script> &\n<em>text</em>'
    case = analysis.cases[0]
    source = analysis.df.copy()
    mask = source.transaction_id == case.tx_ids[0]
    source.loc[mask, ["channel", "city"]] = ['<img src="x">', '=SUM(1,2)']
    modified = replace(analysis, df=source)
    page = case_html(modified, case, note, lang).decode("utf-8")
    assert escape(note) in page and "<script" not in page
    assert "&lt;img" in page and "<img" not in page
    data = case_csv(modified, case, lang).decode("utf-8-sig")
    assert next(csv.DictReader(StringIO(data)))[t("col.city", lang)] == "'=SUM(1,2)"


def test_graph_and_reasons_escape_input(analysis: Analysis) -> None:
    """Подменяет номер счёта и идентификатор операции также в графе и причинах."""
    case = analysis.cases[0]
    account = '</text><script>alert(1)</script>'
    tx_id = '</title><img src="x">'
    mapping = {case.start_account: account, case.tx_ids[0]: tx_id}
    modified = replace(analysis, df=analysis.df.replace(mapping),
                       tx_scores=analysis.tx_scores.replace(mapping))
    reason = Msg("reason.new_receiver", {"sender": account, "receiver": tx_id})
    case = replace(case, start_account=account, reasons=[reason],
                   tx_ids=[tx_id, *case.tx_ids[1:]],
                   roles={mapping.get(a, a): role for a, role in case.roles.items()})
    page = case_html(modified, case, "", "kk").decode()
    assert t("route.note", "kk") not in page
    assert "<script" not in page and "<img" not in page
    assert escape(msg(reason, "kk")) in page
    _check_graph(page, case, "kk")
