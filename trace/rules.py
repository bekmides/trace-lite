"""Поиск подозрительных схем. Каждое правило — отдельная функция find_<схема>."""

from __future__ import annotations

import logging
from bisect import bisect_right
from collections import defaultdict
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import timedelta
from itertools import islice, takewhile
from math import asin, ceil, cos, inf, radians, sin, sqrt
from statistics import median

import pandas as pd

from trace.config import Config
from trace.models import Case, Msg

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Tx:
    """Один перевод. pos — место после сортировки по времени."""

    pos: int
    id: str
    time: pd.Timestamp
    sender: str
    receiver: str
    amount: int
    channel: str
    city: str
    age: int


@dataclass(frozen=True)
class Ledger:
    """Переводы по времени: все, исходящие и входящие по счетам."""

    all: list[Tx]
    out: dict[str, list[Tx]]
    into: dict[str, list[Tx]]


def find_cases(df: pd.DataFrame, cfg: Config) -> list[Case]:
    """Применяет все правила. Дела идут от высокого балла и большой суммы к меньшим."""
    ledger = _ledger(df)
    cases = [case for rule in RULES for case in rule(ledger, cfg)]
    cases.sort(key=lambda case: (-case.score, -case.amount, case.start_time))
    for number, case in enumerate(cases, start=1):
        case.id = number
    return cases


# --- Правила ---------------------------------------------------------------


def find_chains(ledger: Ledger, cfg: Config) -> list[Case]:
    """Цепочка: деньги быстро проходят через посредников, счета не повторяются."""
    paths = [path for tx in ledger.all for path in _chains_from([tx], ledger, cfg)]
    paths.sort(key=lambda path: (-len(path), path[0].pos))
    return [_chain_case(path, cfg) for path in _without_overlap(paths)]


def find_cycles(ledger: Ledger, cfg: Config) -> list[Case]:
    """Кольцо: деньги возвращаются на исходный счёт."""
    paths = [path for tx in ledger.all for path in _cycles_from([tx], ledger, cfg)]
    paths.sort(key=lambda path: (path[0].pos, path[-1].pos))
    return [_cycle_case(path, cfg) for path in _without_overlap(paths)]


def find_splits(ledger: Ledger, cfg: Config) -> list[Case]:
    """Веер и сборка: сумму раздали нескольким счетам, а они собрали её на одном."""
    found = [parts for tx in ledger.all for parts in _splits_from(tx, ledger, cfg)]
    found.sort(key=lambda parts: (-len(parts[1]), parts[0].pos))
    used: set[str] = set()
    cases = []
    for income, outs, gathers in found:
        ids = {tx.id for tx in [income, *outs, *gathers]}
        if not ids & used:
            used |= ids
            cases.append(_split_case(income, outs, gathers, cfg))
    return cases


def find_collectors(ledger: Ledger, cfg: Config) -> list[Case]:
    """Счёт-сборщик: много отправителей, затем почти всё собранное уходит дальше."""
    cases = []
    for account, incoming in ledger.into.items():
        start = 0
        while start < len(incoming):
            found = _collection(incoming, start, ledger.out.get(account, []), cfg)
            if found:
                cases.append(_collector_case(*found, cfg))
            start += len(found[0]) if found else 1
    return cases


def find_structs(ledger: Ledger, cfg: Config) -> list[Case]:
    """Суммы под порогом: серия переводов одной паре чуть ниже круглой суммы."""
    pairs = defaultdict(list)
    for tx in ledger.all:
        if _limit_above(tx.amount, cfg):
            pairs[tx.sender, tx.receiver].append(tx)
    return [
        _struct_case(series, cfg)
        for txs in pairs.values()
        for series in _series(txs, cfg.struct_window, lambda w: len(w) >= cfg.struct_min_count)
    ]


def find_nights(ledger: Ledger, cfg: Config) -> list[Case]:
    """Ночная серия: ночью за час деньги ушли многим разным получателям."""
    cases = []
    for txs in ledger.out.values():
        night = [tx for tx in txs if cfg.night_start_hour <= tx.time.hour < cfg.night_end_hour]
        for series in _series(
            night,
            cfg.night_window,
            lambda w: len({tx.receiver for tx in w}) >= cfg.night_min_receivers,
        ):
            cases.append(_night_case(series, cfg))
    return cases


def find_travels(ledger: Ledger, cfg: Config) -> list[Case]:
    """Невозможная поездка: за это время до второго города не добраться."""
    unknown = sorted({str(tx.city) for tx in ledger.all if tx.city not in cfg.city_coords})
    if unknown:
        log.warning("travel rule skipped for unknown cities: %s", ", ".join(unknown))
    cases = []
    for txs in ledger.out.values():
        for index, (before, after) in enumerate(zip(txs, txs[1:]), start=1):
            if not _too_fast(before, after, cfg):
                continue
            usual = median(tx.amount for tx in txs[:index] + txs[index + 1 :])
            if after.amount >= cfg.travel_amount_ratio * usual:
                cases.append(_travel_case(before, after, usual, cfg))
    return cases


RULES: tuple[Callable[[Ledger, Config], list[Case]], ...] = (
    find_chains,
    find_cycles,
    find_splits,
    find_collectors,
    find_structs,
    find_nights,
    find_travels,
)


# --- Поиск внутри правил ---------------------------------------------------


def _ledger(df: pd.DataFrame) -> Ledger:
    """Стабильно сортирует переводы по времени и раскладывает их по счетам."""
    ledger = Ledger([], defaultdict(list), defaultdict(list))
    rows = df.sort_values("timestamp", kind="stable")
    columns = [
        "transaction_id", "timestamp", "sender_account", "receiver_account",
        "amount", "channel", "city", "sender_account_age_days",
    ]  # fmt: skip
    for pos, row in enumerate(rows[columns].itertuples(index=False, name=None)):
        tx = Tx(pos, *row)
        ledger.all.append(tx)
        ledger.out[tx.sender].append(tx)
        ledger.into[tx.receiver].append(tx)
    return ledger


def _after(txs: list[Tx], tx: Tx, window: timedelta) -> list[Tx]:
    """Переводы из txs, которые идут после tx не позже чем через window."""
    start = bisect_right(txs, tx.pos, key=lambda x: x.pos)
    return _window(txs, start, tx, window)


def _window(txs: list[Tx], start: int, first: Tx, window: timedelta) -> list[Tx]:
    """Переводы начиная с места start, пока от first прошло не больше window."""
    return list(takewhile(lambda tx: tx.time - first.time <= window, islice(txs, start, None)))


def _passes_on(received: int, sent: int, cfg: Config) -> bool:
    """Проверяет, что дальше ушла почти вся полученная сумма, но не больше неё."""
    return received > 0 and cfg.pass_share_min <= sent / received <= cfg.pass_share_max


def _next_steps(path: list[Tx], ledger: Ledger, window: timedelta, cfg: Config) -> list[Tx]:
    """Переводы, которыми последний получатель переслал деньги дальше."""
    last = path[-1]
    later = _after(ledger.out.get(last.receiver, []), last, window)
    return [tx for tx in later if _passes_on(last.amount, tx.amount, cfg)]


def _chains_from(path: list[Tx], ledger: Ledger, cfg: Config) -> Iterator[list[Tx]]:
    """Продолжает цепочку, пока это возможно, и отдаёт готовые длинные пути."""
    seen = {tx.sender for tx in path} | {path[-1].receiver}
    steps = _next_steps(path, ledger, cfg.chain_step, cfg)
    steps = [tx for tx in steps if tx.receiver not in seen]
    for tx in steps:
        yield from _chains_from([*path, tx], ledger, cfg)
    if not steps and len(path) >= cfg.chain_min_steps:
        yield path


def _cycles_from(path: list[Tx], ledger: Ledger, cfg: Config) -> Iterator[list[Tx]]:
    """Ищет пути, которые возвращаются к первому отправителю за cycle_window."""
    if len(path) == cfg.cycle_max_steps:
        return
    seen = {tx.sender for tx in path} | {path[-1].receiver}
    left = cfg.cycle_window - (path[-1].time - path[0].time)
    for tx in _next_steps(path, ledger, left, cfg):
        if tx.receiver not in seen:
            yield from _cycles_from([*path, tx], ledger, cfg)
        elif tx.receiver == path[0].sender and len(path) + 1 >= cfg.cycle_min_steps:
            yield [*path, tx]


def _without_overlap(paths: list[list[Tx]]) -> list[list[Tx]]:
    """Берёт пути по порядку и пропускает те, где перевод уже занят."""
    used: set[str] = set()
    kept = []
    for path in paths:
        ids = {tx.id for tx in path}
        if not ids & used:
            used |= ids
            kept.append(path)
    return kept


def _splits_from(
    income: Tx, ledger: Ledger, cfg: Config
) -> Iterator[tuple[Tx, list[Tx], list[Tx]]]:
    """Ищет раздачу суммы income и её сборку на общем счёте."""
    groups: dict[str, dict[str, tuple[Tx, Tx]]] = defaultdict(dict)
    for out in _after(ledger.out.get(income.receiver, []), income, cfg.split_window):
        for gather in _next_steps([out], ledger, cfg.split_window, cfg):
            if gather.receiver != income.receiver:
                groups[gather.receiver].setdefault(out.receiver, (out, gather))
    for pairs in groups.values():
        outs = [out for out, _ in pairs.values()]
        gathers = [gather for _, gather in pairs.values()]
        total = sum(tx.amount for tx in outs)
        if len(outs) >= cfg.split_min_accounts and _passes_on(income.amount, total, cfg):
            yield income, outs, gathers


def _collection(
    incoming: list[Tx], start: int, outgoing: list[Tx], cfg: Config
) -> tuple[list[Tx], list[Tx]] | None:
    """Ищет самый большой сбор, начатый переводом start, и вывод после него."""
    window = _window(incoming, start, incoming[start], cfg.collector_in_window)
    for size in range(len(window), cfg.collector_min_senders - 1, -1):
        taken = window[:size]
        if len({tx.sender for tx in taken}) < cfg.collector_min_senders:
            return None
        total = sum(tx.amount for tx in taken)
        outs = _payout(_after(outgoing, taken[-1], cfg.collector_out_window), total)
        if outs and sum(tx.amount for tx in outs) >= cfg.collector_out_share * total > 0:
            return taken, outs
    return None


def _payout(later: list[Tx], total: int) -> list[Tx]:
    """Берёт исходящие по порядку, пока их сумма не превысила собранное."""
    taken: list[Tx] = []
    for tx in later:
        if sum(x.amount for x in taken) + tx.amount > total:
            break
        taken.append(tx)
    return taken


def _limit_above(amount: int, cfg: Config) -> int | None:
    """Находит порог, под которым лежит сумма. Ровно на пороге не считается."""
    for limit in cfg.struct_limits:
        if 0 < (limit - amount) / limit <= cfg.struct_gap:
            return limit
    return None


def _series(
    txs: list[Tx], window: timedelta, enough: Callable[[list[Tx]], bool]
) -> Iterator[list[Tx]]:
    """Находит окна, где переводов достаточно, и объединяет пересекающиеся."""
    series: list[Tx] = []
    for index, first in enumerate(txs):
        inside = _window(txs, index, first, window)
        if not enough(inside):
            continue
        if series and first.pos > series[-1].pos:
            yield series
            series = []
        series += [tx for tx in inside if not series or tx.pos > series[-1].pos]
    if series:
        yield series


def _too_fast(before: Tx, after: Tx, cfg: Config) -> bool:
    """Проверяет, что между городами пришлось бы ехать быстрее travel_speed_kmh."""
    if before.city == after.city:
        return False
    if before.city not in cfg.city_coords or after.city not in cfg.city_coords:
        return False
    hours = (after.time - before.time).total_seconds() / 3600
    speed = _distance_km(before.city, after.city, cfg) / hours if hours else inf
    return speed > cfg.travel_speed_kmh


def _distance_km(one: str, two: str, cfg: Config) -> float:
    """Расстояние между городами по формуле гаверсинуса."""
    lat1, lon1 = map(radians, cfg.city_coords[one])
    lat2, lon2 = map(radians, cfg.city_coords[two])
    h = sin((lat2 - lat1) / 2) ** 2 + cos(lat1) * cos(lat2) * sin((lon2 - lon1) / 2) ** 2
    return 2 * cfg.earth_radius_km * asin(sqrt(h))


# --- Сборка дел ------------------------------------------------------------


def _case(
    scheme: str,
    txs: list[Tx],
    start: str,
    roles: dict[str, str],
    reasons: list[Msg],
    amount: int,
    cfg: Config,
) -> Case:
    """Заполняет общие поля дела. Номер ставит find_cases."""
    txs = sorted(txs, key=lambda tx: tx.pos)
    return Case(
        id=0,
        scheme=scheme,
        tx_ids=[tx.id for tx in txs],
        start_account=start,
        roles=roles,
        reasons=reasons,
        innocent=Msg(f"innocent.{scheme}"),
        score=cfg.scheme_scores[scheme],
        amount=int(amount),
        start_time=txs[0].time,
    )


def _chain_case(path: list[Tx], cfg: Config) -> Case:
    """Дело о цепочке: проверку удобно начать с первого посредника."""
    first, second = path[0], path[1]
    roles = {first.sender: "source"}
    roles |= {tx.sender: "middle" for tx in path[1:]}
    roles[path[-1].receiver] = _end_role(path[-1])
    reasons = [
        Msg("reason.chain.count", {"n": len(path), "span": _minutes(path)}),
        _forward_reason(first, second),
        *_young_reason(path[1:], cfg),
    ]
    return _case("chain", path, first.receiver, roles, reasons, first.amount, cfg)


def _cycle_case(path: list[Tx], cfg: Config) -> Case:
    """Дело о кольце. Исходный счёт — отправитель: деньги к нему вернулись."""
    first, last = path[0], path[-1]
    roles = {first.sender: "sender"} | {tx.sender: "middle" for tx in path[1:]}
    reasons = [
        Msg("reason.cycle.count", {"n": len(path), "span": _minutes(path)}),
        Msg(
            "reason.cycle.returned",
            {"account": first.sender, "share": _percent(last.amount, first.amount)},
        ),
    ]
    return _case("cycle", path, first.sender, roles, reasons, first.amount, cfg)


def _split_case(income: Tx, outs: list[Tx], gathers: list[Tx], cfg: Config) -> Case:
    """Дело о веере: входящий перевод, раздача и сборка."""
    splitter, collector = income.receiver, gathers[0].receiver
    roles = {income.sender: "source"} | {tx.receiver: "middle" for tx in outs}
    roles |= {splitter: "splitter", collector: "collector"}
    given = sum(tx.amount for tx in outs)
    gathered = int(sum(tx.amount for tx in gathers))
    out_params = {
        "account": splitter,
        "n": len(outs),
        "share": _percent(given, income.amount),
        "span": _minutes([income, *outs]),
    }
    reasons = [
        Msg("reason.split.out", out_params),
        Msg("reason.split.gather", {"account": collector, "amount": gathered}),
        *_young_reason([*outs, *gathers], cfg),
    ]
    txs = [income, *outs, *gathers]
    return _case("split", txs, splitter, roles, reasons, income.amount, cfg)


def _collector_case(taken: list[Tx], outs: list[Tx], cfg: Config) -> Case:
    """Дело о сборщике: все поступления и вывод собранного."""
    account = taken[0].receiver
    total = int(sum(tx.amount for tx in taken))
    roles = {tx.receiver: "receiver" for tx in outs}
    roles[outs[-1].receiver] = _end_role(outs[-1])
    roles |= {tx.sender: "source" for tx in taken}
    roles[account] = "collector"
    in_params = {
        "n": len({tx.sender for tx in taken}),
        "amount": total,
        "span": _minutes(taken),
    }
    out_params = {
        "account": account,
        "share": _percent(sum(tx.amount for tx in outs), total),
        "span": _minutes([taken[-1], *outs]),
    }
    reasons = [Msg("reason.collector.in", in_params), Msg("reason.collector.out", out_params)]
    return _case("collector", taken + outs, account, roles, reasons, total, cfg)


def _struct_case(series: list[Tx], cfg: Config) -> Case:
    """Дело о суммах под порогом."""
    limits = [_limit_above(tx.amount, cfg) for tx in series]
    gap = max((limit - tx.amount) / limit for limit, tx in zip(limits, series))
    top = max(series, key=lambda tx: tx.amount)
    top_params = {"amount": int(top.amount), "limit": _limit_above(top.amount, cfg)}
    reasons = [
        Msg("reason.struct.count", {"n": len(series), "span": _minutes(series)}),
        Msg("reason.struct.gap", {"share": ceil(round(gap * 100, 6))}),
        Msg("reason.struct.top", top_params),
    ]
    roles = {series[0].sender: "sender", series[0].receiver: "receiver"}
    total = sum(tx.amount for tx in series)
    return _case("struct", series, series[0].sender, roles, reasons, total, cfg)


def _night_case(series: list[Tx], cfg: Config) -> Case:
    """Дело о ночной серии."""
    sender = series[0].sender
    receivers = {tx.receiver for tx in series}
    total = int(sum(tx.amount for tx in series))
    reasons = [
        Msg("reason.night.count", {"n": len(receivers), "span": _minutes(series)}),
        Msg("reason.night.start", {"start": series[0].time}),
        Msg("reason.night.total", {"amount": total}),
    ]
    roles = {receiver: "receiver" for receiver in receivers} | {sender: "sender"}
    return _case("night", series, sender, roles, reasons, total, cfg)


def _travel_case(before: Tx, after: Tx, usual: float, cfg: Config) -> Case:
    """Дело о невозможной поездке: в него входит только вторая операция."""
    move = {
        "before": before.city,
        "after": after.city,
        "km": round(_distance_km(before.city, after.city, cfg)),
        "span": _minutes([before, after]),
    }
    reasons = [
        Msg("reason.travel.move", move),
        Msg("reason.travel.amount", {"amount": int(after.amount), "usual": round(usual)}),
    ]
    roles = {after.receiver: "receiver", after.sender: "sender"}
    return _case("travel", [after], after.sender, roles, reasons, after.amount, cfg)


def _end_role(tx: Tx) -> str:
    """Роль последнего получателя: перевод через банкомат похож на вывод."""
    return "cashout" if tx.channel == "atm" else "receiver"


def _forward_reason(received: Tx, sent: Tx) -> Msg:
    """Причина: счёт быстро переслал почти все деньги."""
    params = {
        "account": sent.sender,
        "share": _percent(sent.amount, received.amount),
        "span": _minutes([received, sent]),
    }
    return Msg("reason.forward", params)


def _young_reason(txs: list[Tx], cfg: Config) -> list[Msg]:
    """Пояснение, что счета отправителей txs новые. Если хоть один старый — пусто."""
    oldest = max(tx.age for tx in txs)
    return [Msg("reason.young", {"n": int(oldest)})] if oldest <= cfg.young_account_days else []


def _minutes(txs: list[Tx]) -> int:
    """Минуты от самого раннего до самого позднего перевода."""
    times = [tx.time for tx in txs]
    return round((max(times) - min(times)).total_seconds() / 60)


def _percent(part: int, whole: int) -> int:
    """Доля в целых процентах."""
    return round(100 * part / whole)
