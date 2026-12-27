"""Единственная точка расчёта: интерфейс и make_results.py берут баллы отсюда."""

from __future__ import annotations

import pandas as pd

from trace.config import DEFAULT, Config
from trace.models import Analysis, Case
from trace.rules import find_cases
from trace.score import score_accounts, score_cases, score_transactions


def analyze(df: pd.DataFrame, cfg: Config = DEFAULT) -> Analysis:
    """Находит схемы, затем считает баллы операций, дел и счетов."""
    cases = find_cases(df, cfg)
    tx_scores = score_transactions(df, cases, cfg)
    cases, tx_scores = score_cases(cases, tx_scores)
    account_scores = score_accounts(df, cases, tx_scores, cfg)
    return Analysis(df, cases, tx_scores, account_scores, _stats(df, cases))


def _stats(df: pd.DataFrame, cases: list[Case]) -> dict[str, int]:
    """Считает общие числа для экрана с данными."""
    accounts = set(df["sender_account"]) | set(df["receiver_account"])
    return {
        "transactions": len(df),
        "accounts": len(accounts),
        "total_amount": int(df["amount"].sum()),
        "cases": len(cases),
    }
