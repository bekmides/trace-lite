"""Общие структуры данных. Вместо готового текста здесь только коды и числа."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import pandas as pd

SCHEMES = ("chain", "cycle", "split", "collector", "night", "struct", "travel")
LEVELS = ("low", "medium", "high")
ROLES = ("source", "middle", "splitter", "collector", "sender", "receiver", "cashout")


@dataclass
class Msg:
    """Код фразы из словаря и значения для неё, без готового текста."""

    code: str
    params: dict[str, Any] = field(default_factory=dict)


@dataclass
class Case:
    """Одна найденная схема переводов."""

    id: int
    scheme: str  # код из SCHEMES
    tx_ids: list[str]  # по времени
    start_account: str  # счёт, с которого удобнее начать проверку
    roles: dict[str, str]  # счёт -> код из ROLES
    reasons: list[Msg]  # от 1 до 3
    innocent: Msg  # возможное обычное объяснение
    score: int  # 0–100
    amount: int  # в тенге
    start_time: datetime


@dataclass
class LoadResult:
    """Итог чтения файла. Если файл не прочитан, df равен None, причина в errors."""

    df: pd.DataFrame | None
    errors: list[Msg] = field(default_factory=list)
    warnings: list[Msg] = field(default_factory=list)


@dataclass
class Analysis:
    """Полный результат анализа, единственный источник баллов для интерфейса.

    tx_scores: transaction_id, risk_score, level, reasons, case_ids.
    account_scores: account, risk_score, level, role, reasons.
    В колонках reasons лежат list[Msg], в case_ids лежат list[int].
    """

    df: pd.DataFrame
    cases: list[Case]
    tx_scores: pd.DataFrame
    account_scores: pd.DataFrame
    stats: dict[str, int]
