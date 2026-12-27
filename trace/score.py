"""Баллы риска для операций, дел и счетов."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import replace
from statistics import median
from typing import Any

import pandas as pd

from trace.config import Config
from trace.models import Case, Msg

TX_COLUMNS = ["transaction_id", "risk_score", "level", "reasons", "case_ids"]
ACCOUNT_COLUMNS = ["account", "risk_score", "level", "role", "reasons"]

# Роли, с которыми счёт получает балл своего дела. Источник и простой получатель
# сюда не входят: у них отдельные правила.
RISK_ROLES = {
    "chain": {"middle", "receiver", "cashout"},
    "cycle": {"sender", "middle"},
    "split": {"splitter", "middle", "collector"},
    "collector": {"collector"},
    "night": {"sender"},
    "struct": {"sender"},
    "travel": {"sender"},
}
VICTIM_SCHEMES = {"chain", "split", "collector"}
RECEIVER_SCHEMES = {"night", "travel"}

Signal = tuple[int, Msg]  # сколько баллов даёт признак и его причина


def level_of(score: int, cfg: Config) -> str:
    """Переводит балл в код уровня: low, medium или high."""
    if score >= cfg.level_high:
        return "high"
    return "medium" if score >= cfg.level_medium else "low"


# --- Операции --------------------------------------------------------------


def score_transactions(df: pd.DataFrame, cases: list[Case], cfg: Config) -> pd.DataFrame:
    """Считает балл каждой операции, порядок строк как в df."""
    by_tx = defaultdict(list)
    for case in cases:
        for tx_id in case.tx_ids:
            by_tx[tx_id].append(case)
    rows = []
    for tx in _with_history(df).itertuples(index=False):
        own = by_tx.get(tx.transaction_id, [])
        score, reasons = _tx_score(tx, own, cfg)
        ids = [case.id for case in own]
        rows.append((tx.transaction_id, score, level_of(score, cfg), reasons, ids))
    return pd.DataFrame(rows, columns=TX_COLUMNS)


def _with_history(df: pd.DataFrame) -> pd.DataFrame:
    """Добавляет обычную сумму отправителя и отметку о первом переводе получателю."""
    table = df.reset_index(drop=True)
    usual = pd.Series(index=table.index, dtype=float)
    for _, amounts in table.groupby("sender_account")["amount"]:
        values = amounts.tolist()
        for place, index in enumerate(amounts.index):
            others = values[:place] + values[place + 1 :]
            if others:
                usual[index] = median(others)
    by_time = table.sort_values("timestamp", kind="stable")
    repeated = by_time.duplicated(["sender_account", "receiver_account"])
    return table.assign(usual=usual, new_receiver=~repeated)


def _tx_score(tx: Any, own: list[Case], cfg: Config) -> tuple[int, list[Msg]]:
    """Возвращает балл операции и её главные причины."""
    if own:
        signals = _case_signals(tx, own, cfg)
    elif _amount_ratio(tx) >= cfg.amount_ratio_huge:
        signals = [(cfg.huge_amount_score, _amount_reason(tx))]
    else:
        signals = _weak_signals(tx, cfg)
    score = min(sum(points for points, _ in signals), cfg.score_max)
    reasons = [reason for _, reason in signals[: cfg.max_reasons]]
    return score, reasons or [Msg("reason.none")]


def _case_signals(tx: Any, own: list[Case], cfg: Config) -> list[Signal]:
    """Признаки операции внутри схемы, от важного к менее важному."""
    top = max(own, key=lambda case: cfg.scheme_scores[case.scheme])
    signals = [(cfg.scheme_scores[top.scheme], top.reasons[0])]
    if _amount_ratio(tx) >= cfg.amount_ratio_big:
        signals.append((cfg.bonus_in_case, _amount_reason(tx)))
    elif top.scheme == "travel":
        # Сумма — условие самого правила: одним городом высокий риск не объяснить.
        signals.append((0, _amount_reason(tx)))
    if len(own) >= cfg.bonus_min_cases:
        signals.append((cfg.bonus_in_case, Msg("reason.many_cases", {"n": len(own)})))
    if tx.sender_account_age_days <= cfg.young_account_days:
        signals.append((cfg.bonus_in_case, _young_reason(tx)))
    return signals


def _weak_signals(tx: Any, cfg: Config) -> list[Signal]:
    """Слабые признаки операции вне схем, от важного к менее важному."""
    signals = []
    if _amount_ratio(tx) >= cfg.amount_ratio_big:
        signals.append((cfg.weak_amount, _amount_reason(tx)))
    if cfg.night_start_hour <= tx.timestamp.hour < cfg.night_end_hour:
        signals.append((cfg.weak_night, Msg("reason.night_hour", {"start": tx.timestamp})))
    if tx.new_receiver:
        pair = {"sender": tx.sender_account, "receiver": tx.receiver_account}
        signals.append((cfg.weak_new_receiver, Msg("reason.new_receiver", pair)))
    if tx.sender_account_age_days <= cfg.young_account_days:
        signals.append((cfg.weak_young, _young_reason(tx)))
    return sorted(signals, key=lambda signal: -signal[0])


def _amount_ratio(tx: Any) -> float:
    """Во сколько раз сумма больше обычной. Нет других операций — признака нет."""
    return tx.amount / tx.usual if tx.usual > 0 else 0.0


def _amount_reason(tx: Any) -> Msg:
    """Причина: сумма больше обычной для этого отправителя."""
    return Msg("reason.amount", {"amount": int(tx.amount), "usual": round(tx.usual)})


def _young_reason(tx: Any) -> Msg:
    """Причина: счёт отправителя открыт недавно."""
    return Msg("reason.young_sender", {"n": int(tx.sender_account_age_days)})


# --- Дела ------------------------------------------------------------------


def score_cases(
    cases: list[Case], tx_scores: pd.DataFrame
) -> tuple[list[Case], pd.DataFrame]:
    """Ставит делу наибольший балл его операций и нумерует дела заново.

    Номера в case_ids меняются вместе с номерами дел.
    """
    score_of = dict(zip(tx_scores["transaction_id"], tx_scores["risk_score"]))
    scored = [replace(c, score=int(max(score_of[tx] for tx in c.tx_ids))) for c in cases]
    scored.sort(key=lambda case: (-case.score, -case.amount, case.start_time))
    new_id = {case.id: number for number, case in enumerate(scored, start=1)}
    ids = [sorted(new_id[old] for old in own) for own in tx_scores["case_ids"]]
    ranked = [replace(case, id=new_id[case.id]) for case in scored]
    return ranked, tx_scores.assign(case_ids=pd.Series(ids, index=tx_scores.index, dtype=object))


# --- Счета -----------------------------------------------------------------


def score_accounts(
    df: pd.DataFrame, cases: list[Case], tx_scores: pd.DataFrame, cfg: Config
) -> pd.DataFrame:
    """Считает балл каждого счёта. У счёта вне дел роль — пустая строка."""
    by_account = defaultdict(list)
    for case in cases:
        for account in case.roles:
            by_account[account].append(case)
    best = _best_outgoing(df, tx_scores)
    rows = []
    for account in sorted(set(df["sender_account"]) | set(df["receiver_account"])):
        own = sorted(by_account.get(account, []), key=lambda case: -case.score)
        score, role, reasons = _account_score(account, own, best.get(account), df, cfg)
        rows.append((account, score, level_of(score, cfg), role, reasons))
    return pd.DataFrame(rows, columns=ACCOUNT_COLUMNS)


def _best_outgoing(df: pd.DataFrame, tx_scores: pd.DataFrame) -> dict[str, tuple[int, list[Msg]]]:
    """Для каждого отправителя находит балл и причины его самой рискованной операции."""
    best: dict[str, tuple[int, list[Msg]]] = {}
    scores = zip(df["sender_account"], tx_scores["risk_score"], tx_scores["reasons"])
    for account, score, reasons in scores:
        if account not in best or score > best[account][0]:
            best[account] = (score, reasons)
    return best


def _account_score(
    account: str, own: list[Case], best: tuple[int, list[Msg]] | None, df: pd.DataFrame, cfg: Config
) -> tuple[int, str, list[Msg]]:
    """Возвращает балл, роль и причины счёта. Дела own идут от высокого балла."""
    for case in own:
        if case.roles[account] in RISK_ROLES[case.scheme]:
            return case.score, case.roles[account], list(case.reasons)
    for case in own:
        if case.scheme in VICTIM_SCHEMES and case.roles[account] == "source":
            return cfg.victim_account_score, "source", [_victim_reason(account, case, df)]
    score, reasons = best or (0, [Msg("reason.none")])
    receives = any(case.scheme in RECEIVER_SCHEMES for case in own)
    limit = cfg.receiver_account_max if receives else cfg.other_account_max
    role = own[0].roles[account] if own else ""
    return min(int(score), limit), role, list(reasons)


def _victim_reason(account: str, case: Case, df: pd.DataFrame) -> Msg:
    """Причина: деньги ушли с этого счёта в схему, владелец мог пострадать."""
    sent = df[(df["sender_account"] == account) & df["transaction_id"].isin(case.tx_ids)]
    return Msg("reason.victim", {"amount": int(sent["amount"].sum())})
