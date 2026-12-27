"""Создаёт results.csv с баллами операций: python make_results.py."""

from __future__ import annotations

import sys
from pathlib import Path

from trace.i18n import msg
from trace.load import load_csv
from trace.pipeline import analyze

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "data" / "transactions.csv"
TARGET = ROOT / "results.csv"


def make_results(source: Path = SOURCE, target: Path = TARGET) -> int:
    """Пишет баллы в target. Возвращает 0, а если файл не прочитан, то 1."""
    loaded = load_csv(str(source))
    if loaded.df is None or loaded.errors:
        for error in loaded.errors:
            print(msg(error, "ru"), file=sys.stderr)
        return 1
    scores = analyze(loaded.df).tx_scores[["transaction_id", "risk_score"]]
    scores.to_csv(target, index=False, encoding="utf-8", lineterminator="\n")
    print(f"{target.name}: {len(scores)}")
    return 0


if __name__ == "__main__":
    sys.exit(make_results())
