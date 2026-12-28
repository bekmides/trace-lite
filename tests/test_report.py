"""Проверки отчёта по делу и выгрузки операций счёта."""

import re
from dataclasses import replace
from datetime import datetime
from html import unescape
from io import BytesIO
from pathlib import Path

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from trace.i18n import LANGS, catalog, city, date, money, msg, t
from trace.load import load_csv
from trace.models import Analysis
from trace.pipeline import analyze
from trace.report import account_csv, case_html

ROOT = Path(__file__).resolve().parents[1]
NUMBERS = range(20)  # В исходном файле 20 дел.
EVIL = "<script>alert(1)</script>"
SCRIPT = re.compile(r"<script.*?</script>", re.DOTALL)


@pytest.fixture(scope="module")
def analysis() -> Analysis:
    """Один раз считает баллы исходного файла."""
    return analyze(load_csv(ROOT / "data" / "transactions.csv").df)


def _visible(page: str) -> str:
    """Оставляет текст страницы без кода, стилей и тегов."""
    body = re.sub(r"<style>.*?</style>", " ", SCRIPT.sub(" ", page), flags=re.DOTALL)
    return unescape(re.sub(r"<[^>]+>", " ", body))


def _figure_code(page: str) -> str:
    """Возвращает данные графа из страницы, раскрывая коды символов."""
    code = next(part for part in SCRIPT.findall(page)[::-1] if "Plotly.newPlot(" in part)
    return re.sub(r"\\u([0-9a-fA-F]{4})", lambda m: chr(int(m[1], 16)), code)


def _words(text: str) -> set[str]:
    """Находит слова на кириллице без учёта регистра."""
    return set(re.findall(r"[а-яёәғқңөұүһі]{2,}", text.lower()))


def _catalog_words(lang: str) -> set[str]:
    """Собирает все слова словаря, включая формы числа."""
    values = catalog(lang).values()
    return _words(" ".join(p for v in values for p in (v.values() if isinstance(v, dict) else [v])))


def _table(data: bytes) -> pd.DataFrame:
    """Читает выгрузку так же, как Excel: с меткой кодировки и точкой с запятой."""
    assert data.startswith(b"\xef\xbb\xbf")
    return pd.read_csv(BytesIO(data), sep=";", encoding="utf-8-sig", dtype=str,
                       keep_default_na=False)


def _tiny(**changes: str) -> Analysis:
    """Анализирует два вымышленных перевода с заданными значениями полей."""
    row = dict(transaction_id="X1", timestamp=pd.Timestamp(2031, 2, 3, 12, 5),
               sender_account="ACC9001", receiver_account="ACC9002", amount=5000,
               channel="card", city="Астана", sender_account_age_days=500)
    return analyze(pd.DataFrame([row | changes, row | {"transaction_id": "X2"}]))


def test_case_count(analysis: Analysis) -> None:
    """Параметры тестов ниже охватывают все дела файла."""
    assert len(analysis.cases) == len(NUMBERS)


@pytest.mark.parametrize("lang", LANGS)
@pytest.mark.parametrize("number", NUMBERS)
def test_case_report(analysis: Analysis, number: int, lang: str) -> None:
    """Отчёт каждого дела содержит все разделы и баллы из analysis."""
    case = analysis.cases[number]
    page = case_html(analysis, case, "ABC-note", lang).decode("utf-8")
    text = _visible(page)
    scores = analysis.tx_scores.set_index("transaction_id")
    level = scores.loc[case.tx_ids].sort_values("risk_score").level.iloc[-1]
    today = datetime.now()
    expected = [
        t(f"scheme.{case.scheme}", lang), money(case.amount, lang),
        t("cases.score", lang, score=case.score), t(f"level.{level}", lang),
        msg(case.innocent, lang), *(msg(reason, lang) for reason in case.reasons),
        "ABC-note", t("report.hint", lang),
        t("report.created", lang, day=today, year=today.year),
    ]
    for phrase in expected:
        assert phrase in text, phrase

    rows = [re.findall(r"<td>(.*?)</td>", row) for row in re.findall(r"<tr>(.*?)</tr>", page)]
    cells = {row[0]: row for row in rows if row}
    source = analysis.df.set_index("transaction_id")
    for tx_id in case.tx_ids:
        tx = source.loc[tx_id]
        assert cells[tx_id][2:5] == [tx.sender_account, tx.receiver_account, money(tx.amount, lang)]
        assert cells[tx_id][-1] == str(scores.risk_score[tx_id])
    for account, role in case.roles.items():
        assert cells[account] == [account, t(f"role.{role}", lang)]


@pytest.mark.parametrize("number", NUMBERS)
def test_kazakh_report_has_no_russian(analysis: Analysis, number: int) -> None:
    """В тексте и графе казахского отчёта нет слов, которые есть только в русском словаре."""
    page = case_html(analysis, analysis.cases[number], "", "kk").decode("utf-8")
    russian = _catalog_words("ru") - _catalog_words("kk")
    assert "перевод" in russian and "посредник" in russian
    found = _words(_visible(page)) | _words(_figure_code(page))
    assert found and not found & russian


@pytest.mark.parametrize("lang", LANGS)
def test_report_works_offline(analysis: Analysis, lang: str) -> None:
    """Код графа лежит внутри страницы, внешних файлов она не просит."""
    page = case_html(analysis, analysis.cases[0], "", lang).decode("utf-8")
    assert "Plotly.newPlot(" in page and len(page) > 1_000_000
    tags = re.findall(r"<script[^>]*>", page) + re.findall(r"<[^>]+>", SCRIPT.sub("", page))
    assert not [tag for tag in tags if re.search(r"\b(src|href)\s*=|^<link", tag)]
    assert "@import" not in SCRIPT.sub("", page)


@pytest.mark.parametrize("lang", LANGS)
def test_note_is_escaped(analysis: Analysis, lang: str) -> None:
    """Код в заметке остаётся текстом, пустая заметка подписана."""
    case = analysis.cases[0]
    clean = case_html(analysis, case, "", lang).decode("utf-8")
    page = case_html(analysis, case, EVIL + "\n<img src=x onerror=alert(2)>", lang).decode("utf-8")
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in page
    assert EVIL not in page and "<img src=x" not in page
    assert page.count("<script") == clean.count("<script")
    assert t("report.no_note", lang) in clean


@pytest.mark.parametrize("lang", LANGS)
def test_file_values_are_escaped(analysis: Analysis, lang: str) -> None:
    """Код в номерах счетов, операций, канале и городе не попадает в страницу и граф."""
    case = analysis.cases[0]
    old = case.start_account
    df = analysis.df.replace({"sender_account": {old: EVIL}, "receiver_account": {old: EVIL}})
    inside = df.transaction_id.isin(case.tx_ids)
    df.loc[inside, ["channel", "city"]] = EVIL
    first = case.tx_ids[0]
    df = df.replace({"transaction_id": {first: EVIL}})
    scores = analysis.tx_scores.replace({"transaction_id": {first: EVIL}})
    roles = {EVIL if account == old else account: role for account, role in case.roles.items()}
    changed = replace(case, tx_ids=[EVIL, *case.tx_ids[1:]], roles=roles, start_account=EVIL)
    page = case_html(replace(analysis, df=df, tx_scores=scores), changed, "", lang).decode("utf-8")
    clean = case_html(analysis, case, "", lang).decode("utf-8")
    assert EVIL not in page
    assert page.count("<script") == clean.count("<script")
    assert "&lt;script&gt;" in page


@pytest.mark.parametrize("lang", LANGS)
def test_csv_for_every_account(analysis: Analysis, lang: str) -> None:
    """Выгрузка каждого счёта содержит все его операции, баллы, уровни и причины."""
    df = analysis.df
    scores = analysis.tx_scores.set_index("transaction_id")
    names = [t(f"col.{key}", lang) for key in ("tx_id", "amount", "city", "score", "level", "reasons")]
    for account in analysis.account_scores.account:
        own = df[(df.sender_account == account) | (df.receiver_account == account)]
        table = _table(account_csv(analysis, account, lang))
        ids = table[names[0]].tolist()
        assert ids == own.sort_values("timestamp", kind="stable").transaction_id.tolist()
        source = own.set_index("transaction_id").loc[ids]
        ready = scores.loc[ids]
        assert table[names[1]].tolist() == [money(value, lang) for value in source.amount]
        assert table[names[2]].tolist() == [city(value, lang) for value in source.city]
        assert table[names[3]].tolist() == ready.risk_score.astype(str).tolist()
        assert table[names[4]].tolist() == [t(f"level.{code}", lang) for code in ready.level]
        assert table[names[5]].tolist() == [
            " · ".join(msg(reason, lang) for reason in reasons) for reasons in ready.reasons]


@pytest.mark.parametrize("lang", LANGS)
@pytest.mark.parametrize("start", ["=", "+", "-", "@", " =", "\t=", "\r=", "\n="])
def test_csv_formulas_are_text(start: str, lang: str) -> None:
    """Ни одна ячейка из файла не начинается со знака формулы."""
    evil = start + 'HYPERLINK("http://x";"y")'
    fields = ("transaction_id", "receiver_account", "channel", "city", "sender_account")
    analysis = _tiny(**dict.fromkeys(fields, evil))
    table = _table(account_csv(analysis, evil, lang))
    assert len(table) == 1
    for key in ("tx_id", "sender", "receiver", "channel", "city"):
        assert table[t(f"col.{key}", lang)].iloc[0].startswith("'"), key
    cells = [str(cell).lstrip() for cell in table.to_numpy().ravel()]
    assert not [cell for cell in cells if cell.startswith(("=", "+", "-", "@"))]


def test_csv_reason_cannot_start_formula() -> None:
    """Казахская причина может начинаться с номера счёта, поэтому тоже защищена."""
    analysis = _tiny()
    reason = catalog("kk")["reason.forward"]
    assert reason.startswith("{account}")
    analysis.tx_scores.at[0, "reasons"] = [replace(
        analysis.tx_scores.reasons[0][0], code="reason.forward",
        params={"account": "=1+1", "share": 90, "span": 5})]
    table = _table(account_csv(analysis, "ACC9001", "kk"))
    assert table[t("col.reasons", "kk")].iloc[0].startswith("'=1+1")


@pytest.mark.parametrize("lang", LANGS)
def test_route_has_two_downloads(analysis: Analysis, lang: str) -> None:
    """На экране «Маршрут» есть обе кнопки, выбор другого счёта экран не ломает."""
    case = analysis.cases[0]
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30)
    state = dict(lang=lang, analysis=analysis, section="route", case_id=case.id, marks={},
                 notes={case.id: EVIL}, step=len(case.tx_ids), account=case.start_account)
    for key, value in state.items():
        app.session_state[key] = value
    app.run()
    app.button(key="account_0").click().run()
    assert not app.exception
    labels = [item.proto.label for item in app.get("download_button")]
    assert labels == [t("route.report", lang), t("route.csv", lang)]


def test_report_date_has_year() -> None:
    """Дата составления читается одинаково полно на обоих языках."""
    day = datetime(2031, 2, 3)
    for lang in LANGS:
        text = t("report.created", lang, day=day, year=day.year)
        assert date(day, lang) in text and "2031" in text
