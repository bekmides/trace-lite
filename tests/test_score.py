"""Проверки баллов операций, дел и счетов и файла results.csv."""

from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd
import pytest

from make_results import TARGET, make_results
from trace.config import DEFAULT
from trace.i18n import msg
from trace.pipeline import analyze
from trace.score import level_of

DATA = Path(__file__).resolve().parent.parent / "data" / "transactions.csv"
NOON = datetime(2030, 1, 10, 12, 0)
DAY = 24 * 60


def run(rows):
    """Анализ маленького примера из строк (минута, от кого, кому, сумма[, возраст[, город]])."""
    data = []
    for number, (minute, sender, receiver, amount, *rest) in enumerate(rows, start=1):
        age, city = (*rest, *(500, "Астана")[len(rest) :])
        moment = NOON + timedelta(minutes=minute)
        data.append((f"X{number}", moment, sender, receiver, amount, "mobile", city, age))
    columns = [
        "transaction_id", "timestamp", "sender_account", "receiver_account",
        "amount", "channel", "city", "sender_account_age_days",
    ]  # fmt: skip
    return analyze(pd.DataFrame(data, columns=columns))


def tx(result, tx_id):
    """Строка с баллом операции."""
    return result.tx_scores.set_index("transaction_id").loc[tx_id]


def account(result, name):
    """Строка с баллом счёта."""
    return result.account_scores.set_index("account").loc[name]


def codes(row):
    """Коды причин в строке."""
    return [reason.code for reason in row["reasons"]]


# --- Файл проекта ----------------------------------------------------------


@pytest.fixture(scope="module")
def df():
    return pd.read_csv(DATA, parse_dates=["timestamp"])


@pytest.fixture(scope="module")
def result(df):
    return analyze(df)


def test_one_row_per_transaction(df, result):
    assert len(result.tx_scores) == 1000
    assert result.tx_scores["transaction_id"].is_unique
    assert result.tx_scores["transaction_id"].tolist() == df["transaction_id"].tolist()


def test_score_groups(result):
    scores = result.tx_scores["risk_score"]
    assert ((scores >= 70).sum(), (scores == 50).sum(), (scores < 40).sum()) == (95, 10, 895)
    assert scores.between(0, 100).all()


@pytest.mark.parametrize(
    "tx_id, score",
    [("T000433", 90), ("T000212", 75), ("T000181", 80), ("T000319", 85), ("T000277", 50)],
)
def test_known_scores(result, tx_id, score):
    assert tx(result, tx_id)["risk_score"] == score


@pytest.mark.parametrize("name", ["ACC0094", "ACC0056", "ACC0033"])
def test_salary_accounts_are_not_high(df, result, name):
    own = result.tx_scores[(df["sender_account"] == name).to_numpy()]
    assert len(own) and (own["risk_score"] < 70).all()


@pytest.mark.parametrize("lang", ["ru", "kk"])
@pytest.mark.parametrize("name", ["tx_scores", "account_scores"])
def test_every_score_is_explained(result, name, lang):
    table = getattr(result, name)
    for score, reasons in zip(table["risk_score"], table["reasons"]):
        texts = [msg(reason, lang) for reason in reasons]
        assert 1 <= len(texts) <= 3 and all(texts)
        if score:
            assert all(any(char.isdigit() for char in text) for text in texts)


def test_every_account_has_a_score(df, result):
    accounts = set(df["sender_account"]) | set(df["receiver_account"])
    assert len(accounts) == 205
    assert set(result.account_scores["account"]) == accounts
    assert result.account_scores["account"].is_unique
    assert result.account_scores["risk_score"].between(0, 100).all()


def test_levels_match_scores(result):
    for table in (result.tx_scores, result.account_scores):
        expected = [level_of(score, DEFAULT) for score in table["risk_score"]]
        assert table["level"].tolist() == expected


def test_case_score_and_links(result):
    """Балл дела равен наибольшему баллу операций, номера дел в двух таблицах совпадают."""
    table = result.tx_scores
    assert [case.id for case in result.cases] == list(range(1, 21))
    for case in result.cases:
        own = table[[case.id in ids for ids in table["case_ids"]]]
        assert own["transaction_id"].tolist() == case.tx_ids
        assert case.score == own["risk_score"].max()
    order = [(case.score, case.amount) for case in result.cases]
    assert order == sorted(order, reverse=True)


def test_results_csv(result, tmp_path):
    """И новый файл, и results.csv в корне совпадают с analyze()."""
    fresh = tmp_path / "results.csv"
    assert make_results(DATA, fresh) == 0
    expected = result.tx_scores[["transaction_id", "risk_score"]]
    for path in (fresh, TARGET):
        assert path.read_text(encoding="utf-8").splitlines()[0] == "transaction_id,risk_score"
        saved = pd.read_csv(path)
        assert saved["risk_score"].dtype == "int64"
        assert saved.to_numpy().tolist() == expected.to_numpy().tolist()


def test_results_csv_is_not_written_on_error(tmp_path):
    target = tmp_path / "results.csv"
    assert make_results(tmp_path / "missing.csv", target) == 1
    assert not target.exists()


# --- Операции без схемы ----------------------------------------------------


def history(amount, age=500, minute=0):
    """Два обычных перевода по 1 000 и один проверяемый, X3."""
    return [(-9 * DAY, "A", "B", 1_000), (-5 * DAY, "A", "B", 1_000), (minute, "A", "B", amount, age)]


@pytest.mark.parametrize(
    "amount, age, minute, score, reasons",
    [
        (2_999, 500, 0, 0, ["reason.none"]),
        (3_000, 500, 0, 15, ["reason.amount"]),
        (9_999, 500, 0, 15, ["reason.amount"]),
        (10_000, 500, 0, 50, ["reason.amount"]),
        (10_000, 5, 12 * 60, 50, ["reason.amount"]),  # ровно 50, слабые признаки не добавляются
        (1_000, 31, 0, 5, ["reason.young_sender"]),
        (1_000, 32, 0, 0, ["reason.none"]),
        (1_000, 500, 12 * 60, 10, ["reason.night_hour"]),  # 00:00
        (1_000, 500, 17 * 60 - 1, 10, ["reason.night_hour"]),  # 04:59
        (1_000, 500, 17 * 60, 0, ["reason.none"]),  # 05:00
        (3_000, 5, 12 * 60, 30, ["reason.amount", "reason.night_hour", "reason.young_sender"]),
    ],
)
def test_weak_signals(amount, age, minute, score, reasons):
    row = tx(run(history(amount, age, minute)), "X3")
    assert (row["risk_score"], codes(row)) == (score, reasons)


def test_single_operation_has_no_usual_amount():
    row = tx(run([(0, "A", "B", 9_000_000)]), "X1")
    assert (row["risk_score"], codes(row)) == (5, ["reason.new_receiver"])


def test_all_weak_signals_stay_low():
    rows = [*history(1_000)[:2], (12 * 60, "A", "NEW", 5_000, 5)]
    row = tx(run(rows), "X3")
    assert row["risk_score"] == 35
    assert len(row["reasons"]) == 3


def test_new_receiver_is_about_the_pair():
    """B уже получал деньги от A, поэтому фраза говорит только об отправителе C."""
    reason = tx(run([(0, "A", "B", 1_000), (60, "C", "B", 1_000)]), "X2")["reasons"][0]
    assert msg(reason, "ru") == "Счёт C впервые в этом файле переводит деньги на счёт B"
    assert msg(reason, "kk") == "Осы файлда C шотынан B шотына алғашқы аударым"


def test_new_receiver_uses_time_not_row_order():
    result = run([(60, "A", "B", 1_000), (0, "A", "B", 1_000)])
    assert codes(tx(result, "X1")) == ["reason.none"]
    assert codes(tx(result, "X2")) == ["reason.new_receiver"]


# --- Операции и счета в схеме ----------------------------------------------

CHAIN = [(0, "A", "B", 100_000), (20, "B", "C", 95_000, 5), (40, "C", "D", 90_000)]


def test_chain_scores():
    result = run([*CHAIN, (5 * DAY, "A", "Z", 1_000)])
    assert tx(result, "X1")["risk_score"] == 90  # 85 и сумма от 3 медиан
    assert tx(result, "X2")["risk_score"] == 90  # 85 и новый счёт
    assert tx(result, "X3")["risk_score"] == 85
    assert result.cases[0].score == 90
    scores = {name: account(result, name)["risk_score"] for name in "ABCDZ"}
    assert scores == {"A": 50, "B": 90, "C": 90, "D": 90, "Z": 0}
    assert codes(account(result, "A")) == ["reason.victim"]


def test_operation_in_two_schemes():
    """Быстрое кольцо из четырёх переводов — ещё и цепочка из первых трёх."""
    result = run([*CHAIN, (60, "D", "A", 88_000)])
    assert sorted(case.scheme for case in result.cases) == ["chain", "cycle"]
    assert tx(result, "X1")["case_ids"] == [1, 2]
    assert tx(result, "X1")["risk_score"] == 90
    assert tx(result, "X2")["risk_score"] == 95
    assert tx(result, "X4")["risk_score"] == 85
    assert "reason.many_cases" in codes(tx(result, "X1"))
    assert account(result, "A")["risk_score"] == 95  # участник кольца, а не только источник


def test_collector_accounts():
    rows = [(60 * n, f"P{n}", "C", 11_000 + 100 * n) for n in range(8)]
    result = run([*rows, (600, "C", "D", 80_000)])
    assert account(result, "P0")["risk_score"] == 50
    assert account(result, "C")["risk_score"] == result.cases[0].score == 80
    assert account(result, "D")["risk_score"] == 0


def test_split_accounts():
    out = [(10 + n, "S", f"P{n}", 95_000) for n in range(3)]
    gather = [(30 + n, f"P{n}", "C", 92_000) for n in range(3)]
    result = run([(0, "A", "S", 300_000), *out, *gather])
    assert [case.scheme for case in result.cases] == ["split"]
    assert account(result, "A")["risk_score"] == 50
    assert codes(account(result, "A")) == ["reason.victim"]
    assert {account(result, name)["risk_score"] for name in ("S", "P0", "C")} == {85}


def test_night_receiver_stays_low():
    """У получателя есть своя операция на 50, но его балл не выше 39."""
    night = [(13 * 60 + n, "A", f"B{n}", 20_000) for n in range(4)]
    own = [(-9 * DAY, "B0", "Z", 1_000), (-5 * DAY, "B0", "Z", 50_000)]
    result = run([*night, *own])
    assert tx(result, "X6")["risk_score"] == 50
    assert account(result, "B0")["risk_score"] == 39
    assert account(result, "B1")["risk_score"] == 0
    assert account(result, "A")["risk_score"] == result.cases[0].score == 75


def test_travel_receiver_stays_low():
    rows = [(0, "A", "B", 5_000), (20, "A", "D", 50_000, 500, "Алматы")]
    result = run(rows)
    assert [case.scheme for case in result.cases] == ["travel"]
    assert account(result, "A")["risk_score"] == 80
    assert account(result, "D")["risk_score"] <= 39


def test_travel_always_explains_the_amount():
    """Сумма в 2,4 раза больше обычной не даёт +5, но без неё поездки бы не было."""
    rows = [(-DAY, "A", "B", 5_000), (0, "A", "B", 5_000), (20, "A", "D", 12_000, 5, "Алматы")]
    row = tx(run(rows), "X3")
    assert row["risk_score"] == 80  # 75 и новый счёт, за сумму добавки нет
    assert codes(row) == ["reason.travel.move", "reason.amount", "reason.young_sender"]


def test_project_travels_explain_the_amount(result):
    travels = [case.tx_ids[0] for case in result.cases if case.scheme == "travel"]
    assert len(travels) == 4
    for tx_id in travels:
        assert codes(tx(result, tx_id)).count("reason.amount") == 1
    assert tx(result, "T000800")["risk_score"] == 75


def test_empty_table():
    result = run([])
    assert (len(result.tx_scores), len(result.account_scores), result.cases) == (0, 0, [])
