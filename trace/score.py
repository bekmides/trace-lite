"""Баллы риска для операций и счетов."""

from __future__ import annotations

import pandas as pd

from trace.config import Config
from trace.models import Case

TX_COLUMNS = ["transaction_id", "risk_score", "level", "reasons", "case_ids"]
ACCOUNT_COLUMNS = ["account", "risk_score", "level", "role", "reasons"]


def level_of(score: int, cfg: Config) -> str:
    """Переводит балл в код уровня: low, medium или high."""
    if score >= cfg.level_high:
        return "high"
    return "medium" if score >= cfg.level_medium else "low"


def score_transactions(df: pd.DataFrame, cases: list[Case], cfg: Config) -> pd.DataFrame:
    """Считает балл каждой операции, порядок строк как в df.

    Заглушка: операция получает балл своего дела, остальные получают 0.
    """
    rows = []
    for tx_id in df["transaction_id"]:
        own = [case for case in cases if tx_id in case.tx_ids]
        top = max(own, key=lambda case: case.score, default=None)
        score = top.score if top else 0
        reasons = list(top.reasons) if top else []
        rows.append((tx_id, score, level_of(score, cfg), reasons, [c.id for c in own]))
    return pd.DataFrame(rows, columns=TX_COLUMNS)


def score_accounts(
    df: pd.DataFrame, cases: list[Case], tx_scores: pd.DataFrame, cfg: Config
) -> pd.DataFrame:
    """Считает балл каждого счёта. У счёта вне дел роль — пустая строка.

    Заглушка: счёт получает балл своего дела, tx_scores пока не используется.
    """
    rows = []
    for account in sorted(set(df["sender_account"]) | set(df["receiver_account"])):
        own = [case for case in cases if account in case.roles]
        top = max(own, key=lambda case: case.score, default=None)
        score = top.score if top else 0
        role = top.roles[account] if top else ""
        reasons = list(top.reasons) if top else []
        rows.append((account, score, level_of(score, cfg), role, reasons))
    return pd.DataFrame(rows, columns=ACCOUNT_COLUMNS)
