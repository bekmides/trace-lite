"""Группы счетов, связанных операциями из найденных дел."""

from __future__ import annotations

from dataclasses import dataclass

import networkx as nx

from trace.models import Analysis, Case


@dataclass
class Group:
    """Связанные между собой счета и дела, в которые они входят."""

    id: int  # место в списке, начиная с единицы
    accounts: list[str]  # по номеру счёта
    case_ids: list[int]  # сначала больший балл
    tx_ids: list[str]  # по времени, без повторов
    amount: int  # каждая операция учтена один раз
    score: int  # наибольший балл среди дел
    shared: list[str]  # счета, которые входят в два дела и более


def _case_accounts(analysis: Analysis) -> dict[int, set[str]]:
    """Собирает счета каждого дела по его операциям."""
    rows = analysis.df.set_index("transaction_id")
    return {case.id: set(rows.loc[case.tx_ids, ["sender_account", "receiver_account"]].stack())
            for case in analysis.cases}


def _group(analysis: Analysis, accounts: set[str], members: dict[int, set[str]]) -> Group:
    """Сводит дела одной связной части, не пересчитывая их баллы."""
    cases: list[Case] = [case for case in analysis.cases if members[case.id] & accounts]
    cases.sort(key=lambda case: (-case.score, case.id))
    tx_ids = {tx_id for case in cases for tx_id in case.tx_ids}
    rows = analysis.df[analysis.df.transaction_id.isin(tx_ids)]
    rows = rows.sort_values(["timestamp", "transaction_id"])
    shared = [a for a in sorted(accounts) if sum(a in members[case.id] for case in cases) > 1]
    return Group(0, sorted(accounts), [case.id for case in cases], rows.transaction_id.tolist(),
                 int(rows.amount.sum()), max(case.score for case in cases), shared)


def find_groups(analysis: Analysis) -> list[Group]:
    """Находит связные части графа, в котором есть только операции из дел."""
    used = {tx_id for case in analysis.cases for tx_id in case.tx_ids}
    rows = analysis.df[analysis.df.transaction_id.isin(used)]
    graph = nx.Graph()
    graph.add_edges_from(zip(rows.sender_account, rows.receiver_account))
    members = _case_accounts(analysis)
    groups = [_group(analysis, part, members) for part in nx.connected_components(graph)]
    groups.sort(key=lambda g: (-len(g.case_ids), -len(g.accounts), g.accounts[0]))
    for number, group in enumerate(groups, 1):
        group.id = number
    return groups
