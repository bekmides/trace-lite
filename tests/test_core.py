"""Проверки семи правил: на файле проекта и на маленьких искусственных примерах."""

from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd
import pytest

from trace.config import DEFAULT
from trace.i18n import msg
from trace.models import ROLES
from trace.pipeline import analyze
from trace.rules import find_cases

DATA = Path(__file__).resolve().parent.parent / "data" / "transactions.csv"
NOON = datetime(2030, 1, 10, 12, 0)
MIDNIGHT = datetime(2030, 1, 10, 0, 0)
HOUR = 60
DAY = 24 * HOUR


def table(rows, start=NOON):
    """Собирает df из строк (минута, от кого, кому, сумма[, канал[, город]])."""
    data = []
    for number, (minute, sender, receiver, amount, *rest) in enumerate(rows, start=1):
        channel, city = (*rest, *("mobile", "Астана")[len(rest) :])
        moment = start + timedelta(minutes=minute)
        data.append((f"X{number}", moment, sender, receiver, amount, channel, city, 500))
    columns = [
        "transaction_id", "timestamp", "sender_account", "receiver_account",
        "amount", "channel", "city", "sender_account_age_days",
    ]  # fmt: skip
    return pd.DataFrame(data, columns=columns)


def find(rows, start=NOON):
    """Дела, найденные в маленьком примере."""
    return find_cases(table(rows, start), DEFAULT)


def only(rows, scheme, start=NOON):
    """Проверяет, что найдено ровно одно дело нужной схемы, и возвращает его."""
    cases = find(rows, start)
    assert [case.scheme for case in cases] == [scheme]
    return cases[0]


# --- Файл проекта ----------------------------------------------------------


@pytest.fixture(scope="module")
def df():
    return pd.read_csv(DATA, parse_dates=["timestamp"])


@pytest.fixture(scope="module")
def cases(df):
    return find_cases(df, DEFAULT)


@pytest.mark.parametrize(
    "scheme, case_count, tx_count",
    [
        ("chain", 5, 22),
        ("collector", 2, 24),
        ("struct", 3, 16),
        ("night", 3, 15),
        ("cycle", 2, 7),
        ("split", 1, 7),
        ("travel", 4, 4),
    ],
)
def test_project_file(cases, scheme, case_count, tx_count):
    own = [case for case in cases if case.scheme == scheme]
    assert (len(own), sum(len(case.tx_ids) for case in own)) == (case_count, tx_count)


def test_project_totals(cases):
    assert len(cases) == 20
    assert len({tx for case in cases for tx in case.tx_ids}) == 95


def test_case_contract(df, cases):
    time = df.set_index("transaction_id")["timestamp"]
    assert [case.id for case in cases] == list(range(1, len(cases) + 1))
    for case in cases:
        moments = time[case.tx_ids]
        assert moments.is_monotonic_increasing
        assert case.start_time == moments.iloc[0]
        rows = df[df["transaction_id"].isin(case.tx_ids)]
        assert set(case.roles) == set(rows["sender_account"]) | set(rows["receiver_account"])
        assert set(case.roles.values()) <= set(ROLES)
        assert case.start_account in case.roles
        assert 1 <= len(case.reasons) <= 3
        assert DEFAULT.level_high <= case.score <= 100


@pytest.mark.parametrize("lang", ["ru", "kk"])
def test_every_phrase_has_a_number(cases, lang):
    """Строгий режим из conftest превращает любую нехватку перевода в ошибку."""
    for case in cases:
        assert msg(case.innocent, lang)
        for reason in case.reasons:
            assert any(char.isdigit() for char in msg(reason, lang))


def test_order_of_rows_does_not_matter(df, cases):
    shuffled = df.sample(frac=1, random_state=1)
    assert find_cases(shuffled, DEFAULT) == cases


def test_high_score_only_inside_cases(df, cases):
    result = analyze(df)
    high = result.tx_scores[result.tx_scores["risk_score"] >= DEFAULT.level_high]
    assert set(high["transaction_id"]) == {tx for case in cases for tx in case.tx_ids}


def test_known_chain(cases):
    case = next(case for case in cases if "T000433" in case.tx_ids)
    assert case.tx_ids == ["T000433", "T000435", "T000437", "T000438"]
    assert case.start_account == "ACC0127"
    assert case.roles["ACC0214"] == "source"
    assert case.roles["ACC0060"] == "cashout"
    assert [msg(reason, "ru") for reason in case.reasons] == [
        "4 перевода подряд за 1 ч 18 мин",
        "Счёт ACC0127 переслал 94% денег через 25 мин",
        "Счета посредников открыты недавно: возраст до 17 дней",
    ]
    assert msg(case.reasons[1], "kk") == (
        "ACC0127 шоты ақшаны әрі қарай жіберген: үлесі 94%, аралығы 25 мин"
    )


# --- chain -----------------------------------------------------------------

CHAIN = [(0, "A", "B", 100_000), (20, "B", "C", 95_000), (40, "C", "D", 90_000)]


def test_chain():
    case = only([*CHAIN, (60, "D", "E", 85_000, "atm")], "chain")
    assert case.tx_ids == ["X1", "X2", "X3", "X4"]  # одна самая длинная, без кусочков
    assert case.start_account == "B"
    assert case.roles == {"A": "source", "B": "middle", "C": "middle", "D": "middle", "E": "cashout"}
    assert case.amount == 100_000


def test_chain_without_atm_ends_with_receiver():
    assert only(CHAIN, "chain").roles["D"] == "receiver"


@pytest.mark.parametrize("gap, found", [(60, 1), (61, 0)])
def test_chain_time_limit(gap, found):
    assert len(find([*CHAIN[:2], (20 + gap, "C", "D", 90_000)])) == found


@pytest.mark.parametrize("amount, found", [(85_000, 1), (84_999, 0), (100_000, 1), (100_001, 0)])
def test_chain_share_limits(amount, found):
    rows = [(0, "A", "B", 100_000), (9, "B", "C", 100_000), (18, "C", "D", amount)]
    assert len(find(rows)) == found


def test_two_steps_are_not_a_chain():
    assert find(CHAIN[:2]) == []


# --- cycle -----------------------------------------------------------------


def ring(step):
    """Кольцо из трёх переводов с шагом step минут."""
    return [(0, "A", "B", 70_000), (step, "B", "C", 69_000), (2 * step, "C", "A", 68_000)]


def test_cycle():
    case = only(ring(5 * HOUR), "cycle")
    assert case.tx_ids == ["X1", "X2", "X3"]
    assert case.start_account == "A"
    assert case.roles == {"A": "sender", "B": "middle", "C": "middle"}


@pytest.mark.parametrize("step, found", [(DAY, 1), (DAY + 1, 0), (5 * DAY // 2, 0)])
def test_cycle_window(step, found):
    """Ровно 48 часов подходит, больше нет; последний случай — кольцо за 5 дней."""
    assert len(find(ring(step))) == found


def test_simple_refund_is_not_a_cycle():
    assert find([(0, "A", "B", 70_000), (90, "B", "A", 70_000)]) == []


# --- split -----------------------------------------------------------------

FAN = [
    (0, "A", "S", 300_000),
    (10, "S", "P1", 100_000),
    (12, "S", "P2", 90_000),
    (14, "S", "P3", 95_000),
]
GATHER = [(30, "P1", "C", 97_000), (32, "P2", "C", 88_000), (34, "P3", "C", 92_000)]


def test_split():
    case = only(FAN + GATHER, "split")
    assert case.tx_ids == [f"X{number}" for number in range(1, 8)]
    assert case.start_account == "S"
    assert case.amount == 300_000
    middle = {"P1": "middle", "P2": "middle", "P3": "middle"}
    assert case.roles == {"A": "source", "S": "splitter", "C": "collector"} | middle


def test_split_without_common_receiver():
    """Похожий случай: деньги раздали, но дальше они разошлись по разным счетам."""
    apart = [(m, sender, f"Z{sender}", amount) for m, sender, _, amount in GATHER]
    assert find(FAN + apart) == []


# --- collector -------------------------------------------------------------


def gifts(count):
    """Взносы от count разных людей, по одному в час."""
    return [(n * HOUR, f"P{n}", "C", 11_000 + 100 * n) for n in range(count)]


def test_collector():
    case = only([*gifts(8), (10 * HOUR, "C", "D", 80_000, "atm")], "collector")
    assert len(case.tx_ids) == 9
    assert case.start_account == "C"
    assert (case.roles["P0"], case.roles["C"], case.roles["D"]) == ("source", "collector", "cashout")


@pytest.mark.parametrize(
    "rows",
    [
        gifts(12),  # общий сбор: деньги остались на счёте
        [*gifts(8), (10 * HOUR, "C", "D", 40_000)],  # ушла меньшая часть
        [*gifts(8), (7 * HOUR + DAY + 1, "C", "D", 80_000)],  # ушло позже чем через сутки
        [*gifts(7), (10 * HOUR, "C", "D", 75_000)],  # мало отправителей
    ],
)
def test_ordinary_collection(rows):
    assert find(rows) == []


# --- struct ----------------------------------------------------------------


def test_struct():
    case = only([(0, "A", "B", 99_000), (60, "A", "B", 95_000), (120, "A", "B", 49_500)], "struct")
    assert len(case.tx_ids) == 3
    assert case.start_account == "A"
    assert case.roles == {"A": "sender", "B": "receiver"}


@pytest.mark.parametrize(
    "rows",
    [
        [(n * HOUR, "A", "B", 94_999) for n in range(3)],  # ниже порога больше чем на 5%
        [(n * HOUR, "A", "B", 100_001) for n in range(3)],  # выше порога
        [(n * HOUR, "A", "B", 50_000) for n in range(3)],  # ровно на пороге
        [(n * HOUR, "A", f"B{n}", 99_000) for n in range(3)],  # разные получатели
        [(n * DAY, "A", "B", 99_000) for n in range(3)],  # по одному в день
    ],
)
def test_ordinary_repeated_transfers(rows):
    assert find(rows) == []


def test_struct_just_below_limit():
    """На один тенге ниже порога — уже схема, и в объяснении не ноль процентов."""
    case = only([(n * HOUR, "A", "B", 49_999) for n in range(3)], "struct")
    assert msg(case.reasons[1], "ru") == "Каждая сумма ниже порога не больше чем на 1%"


# --- night -----------------------------------------------------------------


def test_night():
    rows = [(3 * HOUR + 5 * n, "A", f"B{n}", 20_000 + n) for n in range(4)]
    case = only(rows, "night", MIDNIGHT)
    assert case.start_account == "A"
    assert case.roles["B0"] == "receiver"


@pytest.mark.parametrize(
    "minutes, found",
    [
        ((0, 5, 10, 60), 1),  # полночь входит, ровно час тоже
        ((0, 5, 10, 61), 0),
        ((290, 292, 294, 299), 1),
        ((290, 292, 294, 300), 0),  # 05:00 уже не ночь
    ],
)
def test_night_limits(minutes, found):
    rows = [(minute, "A", f"B{minute}", 20_000) for minute in minutes]
    assert len(find(rows, MIDNIGHT)) == found


def test_same_receiver_at_night():
    assert find([(5 * n, "A", "B", 20_000) for n in range(6)], MIDNIGHT) == []


def test_salary():
    """Зарплата: один отправитель, много получателей, но днём."""
    assert find([(3 * n, "FIRM", f"W{n}", 200_000 + 7_000 * n) for n in range(15)]) == []


# --- travel ----------------------------------------------------------------

USUAL = [(-3 * DAY, "A", "B", 5_000, "card", "Астана"), (0, "A", "C", 6_000, "card", "Астана")]


def test_travel():
    case = only([*USUAL, (20, "A", "D", 11_000, "card", "Алматы")], "travel")
    assert case.tx_ids == ["X3"]  # только вторая операция
    assert case.roles == {"A": "sender", "D": "receiver"}


@pytest.mark.parametrize(
    "last",
    [
        (20, "A", "D", 10_999, "card", "Алматы"),  # сумма меньше двух медиан
        (3 * HOUR, "A", "D", 50_000, "card", "Алматы"),  # можно было долететь
        (20, "A", "D", 50_000, "card", "Астана"),  # город тот же
    ],
)
def test_ordinary_trip(last):
    assert find([*USUAL, last]) == []


def test_travel_at_the_same_moment():
    assert only([*USUAL, (0, "A", "D", 50_000, "card", "Алматы")], "travel").tx_ids == ["X3"]


def test_unknown_city_is_skipped_with_warning(caplog):
    assert find([*USUAL, (20, "A", "D", 50_000, "card", "Неизвестный")]) == []
    assert "Неизвестный" in caplog.text


# --- Пустые и странные данные ----------------------------------------------


def test_empty_table():
    assert find([]) == []


def test_zero_amounts_do_not_crash():
    rows = [(n, f"P{n}", "C", 0) for n in range(9)] + [(20, "C", "D", 0), (30, "D", "P1", 0)]
    assert find(rows) == []
