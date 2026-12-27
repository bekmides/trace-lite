"""Поиск подозрительных схем."""

from __future__ import annotations

import pandas as pd

from trace.config import Config
from trace.models import Case, Msg


def find_cases(df: pd.DataFrame, cfg: Config) -> list[Case]:
    """Возвращает найденные схемы.

    Заглушка: пока правил нет, отдаёт один пример из первых строк файла.
    """
    if df.empty:
        return []
    return [_example_case(df, cfg)]


def _example_case(df: pd.DataFrame, cfg: Config) -> Case:
    """Собирает пример цепочки. Удалить, когда появятся настоящие правила."""
    rows = df.head(cfg.example_rows).sort_values("timestamp")
    first, last = rows.iloc[0], rows.iloc[-1]
    minutes = int((last["timestamp"] - first["timestamp"]).total_seconds() // 60)
    amount = int(first["amount"])
    return Case(
        id=1,
        scheme="chain",
        tx_ids=rows["transaction_id"].tolist(),
        start_account=first["receiver_account"],
        roles=_example_roles(rows),
        reasons=[
            Msg("reason.chain.count", {"n": len(rows), "span": minutes}),
            Msg(
                "reason.chain.first",
                {"amount": amount, "day": first["timestamp"], "city": first["city"]},
            ),
        ],
        innocent=Msg("innocent.chain"),
        score=cfg.example_score,
        amount=amount,
        start_time=first["timestamp"],
    )


def _example_roles(rows: pd.DataFrame) -> dict[str, str]:
    """Первый отправитель — источник, последний получатель — вывод, остальные — посредники."""
    accounts = rows[["sender_account", "receiver_account"]].to_numpy().ravel()
    roles = {account: "middle" for account in accounts}
    roles[accounts[-1]] = "cashout"
    roles[accounts[0]] = "source"
    return roles
