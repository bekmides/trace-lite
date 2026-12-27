"""Проверки устойчивости анализа на исходных и независимо размеченных данных."""

from datetime import timedelta
from pathlib import Path
from random import Random
from time import perf_counter

import pandas as pd
import pytest

from tools.generate import generate, write_csv
from trace.load import load_csv
from trace.models import Analysis
from trace.pipeline import analyze

SOURCE = Path(__file__).resolve().parents[1] / "data" / "transactions.csv"
ACCOUNTS = ["sender_account", "receiver_account"]
SCHEMES = {"chain", "cycle", "split", "collector", "night", "struct", "travel"}
NORMAL = {"payment", "salary", "collection", "purchase"}


def read(path: Path) -> pd.DataFrame:
    """Загружает CSV тем же способом, что и основной анализ."""
    loaded = load_csv(str(path))
    assert loaded.df is not None and not loaded.errors, loaded.errors
    return loaded.df


def transformed(df: pd.DataFrame) -> pd.DataFrame:
    """Меняет имена счетов взаимно однозначно, сдвигает время и мешает строки."""
    names = sorted(set(df.sender_account) | set(df.receiver_account))
    Random(63).shuffle(names)
    mapping = {name: f"ACC{i:07d}" for i, name in enumerate(names, 1)}
    assert set(mapping.values()).isdisjoint(names)
    copy = df.copy()
    for column in ACCOUNTS:
        copy[column] = df[column].map(mapping)
    copy["timestamp"] = df.timestamp + pd.offsets.Day(63)
    return copy.sample(frac=1, random_state=63, ignore_index=True)


def scores(df: pd.DataFrame) -> pd.Series:
    """Сопоставляет баллы по уникальному идентификатору операции."""
    table = analyze(df).tx_scores.set_index("transaction_id", verify_integrity=True)
    assert set(table.index) == set(df.transaction_id)
    return table.risk_score.sort_index()


def test_renamed_shifted_shuffled_csv(tmp_path: Path) -> None:
    """Проверяет все исходные операции после трёх преобразований и чтения CSV."""
    original = read(SOURCE)
    assert len(original) == original.transaction_id.nunique() == 1000
    path = tmp_path / "transformed.csv"
    transformed(original).to_csv(path, index=False)
    changed = read(path)
    assert not original.transaction_id.equals(changed.transaction_id)
    ordered = changed.set_index("transaction_id").loc[original.transaction_id]
    assert all(after == before + timedelta(days=63)
               for before, after in zip(original.timestamp, ordered.timestamp, strict=True))
    assert set(changed[ACCOUNTS].to_numpy().flat).isdisjoint(original[ACCOUNTS].to_numpy().flat)
    pd.testing.assert_series_equal(scores(original), scores(changed))


def test_seed_and_files(tmp_path: Path) -> None:
    """Проверяет повторяемость, отдельный файл меток и изменение сценариев."""
    write_csv(tmp_path, seed=42)
    df = read(tmp_path / "transactions.csv")
    labels = pd.read_csv(tmp_path / "labels.csv", keep_default_na=False)
    expected, truth = generate(seed=42)
    pd.testing.assert_frame_equal(df, expected, check_dtype=False)
    pd.testing.assert_frame_equal(labels, truth)
    assert list(df.columns) == list(read(SOURCE).columns)
    assert len(df) == len(labels) == df.transaction_id.nunique() == 1000
    assert set(df.transaction_id) == set(labels.transaction_id)
    assert set(labels.loc[labels.case_id == 0, "label"]) == NORMAL
    assert set(labels.loc[labels.case_id > 0, "label"]) == SCHEMES
    other, other_labels = generate(seed=43)
    assert not df.amount.equals(other.amount)
    assert not df.timestamp.equals(other.timestamp)
    assert not labels.groupby("label").size().equals(other_labels.groupby("label").size())


def check_cases(result: Analysis, labels: pd.DataFrame) -> None:
    """Сверяет тип и полный состав каждого дела, а также все высокие баллы."""
    marked = labels[labels.case_id > 0]
    expected = [
        (kind, sorted(group.transaction_id))
        for (_, kind), group in marked.groupby(["case_id", "label"])
    ]
    for _, segment in marked[marked.chain_id != ""].groupby("chain_id"):
        expected.append(("chain", sorted(segment.transaction_id)))
    expected.sort()
    actual = sorted((case.scheme, sorted(case.tx_ids)) for case in result.cases)
    assert actual == expected
    scores = result.tx_scores
    high = scores.loc[scores.risk_score >= 70, "transaction_id"]
    assert set(high) == set(marked.transaction_id)


@pytest.mark.parametrize("seed", [0, 1, 42, 2026])
def test_generated_cases(seed: int) -> None:
    """Проверяет полноту обнаружения и отсутствие ложных срабатываний."""
    df, labels = generate(seed)
    check_cases(analyze(df), labels)


@pytest.mark.parametrize("rows", [1000, 10_000])
def test_analysis_size(rows: int) -> None:
    """Измеряет только анализ и проверяет, что ни одна строка не потеряна."""
    df, _ = generate(seed=17, rows=rows)
    assert len(df) == rows
    start = perf_counter()
    result = analyze(df)
    elapsed = perf_counter() - start
    if rows == 1000:
        assert elapsed < 5, f"analyze: {elapsed:.3f} s"
    assert len(result.tx_scores) == rows
    assert set(result.tx_scores.transaction_id) == set(df.transaction_id)
