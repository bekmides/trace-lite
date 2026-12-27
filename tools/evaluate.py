"""Разметка наша, данные синтетические. Это не оценка жюри."""

from __future__ import annotations

import sys
from collections import Counter
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__" and not __package__:
    sys.path.insert(0, str(ROOT))

from tools.generate import generate
from trace.config import DEFAULT as CFG
from trace.pipeline import analyze

SEEDS = range(20)
SCHEMES = ("all", *CFG.scheme_scores)


def expected_ids(labels: pd.DataFrame) -> dict[str, set[str]]:
    """Собирает эталон до анализа с учётом цепочек внутри обычных колец."""
    marked = labels[labels.case_id > 0]
    truth = {key: set(marked.loc[marked.label == key, "transaction_id"])
             for key in CFG.scheme_scores}
    truth["chain"].update(marked.loc[marked.chain_id != "", "transaction_id"])
    truth["all"] = set(marked.transaction_id)
    return truth


def detected_ids(transfers: pd.DataFrame) -> dict[str, set[str]]:
    """Читает высокий риск и состав дел из одного запуска анализа."""
    result = analyze(transfers)
    found = {key: set() for key in SCHEMES}
    for case in result.cases:
        found[case.scheme].update(case.tx_ids)
    scores = result.tx_scores
    found["all"] = set(scores.loc[scores.risk_score >= CFG.level_high, "transaction_id"])
    return found


def examples(mode: str, seed: int, labels: pd.DataFrame, truth: set[str],
             found: dict[str, set[str]], samples: dict[tuple, dict]) -> None:
    """Сохраняет по одной операции из разных сценариев для каждого вида ошибки."""
    for error, ids in (("FN", truth - found["all"]), ("FP", found["all"] - truth)):
        for row in labels[labels.transaction_id.isin(ids)].itertuples():
            key = (mode, error, row.label, row.case_id)
            schemes = [k for k in CFG.scheme_scores if row.transaction_id in found[k]]
            samples.setdefault(key, dict(mode=mode, seed=seed, error=error,
                                         transaction_id=row.transaction_id, case_id=row.case_id,
                                         label=row.label, detected=", ".join(schemes) or "—"))


def evaluate(mode: str, samples: dict[tuple, dict]) -> list[dict]:
    """Суммирует совпадения и ошибки по запускам без смешивания идентификаторов."""
    counts = {key: Counter() for key in SCHEMES}
    for seed in SEEDS:
        transfers, labels = generate(seed, hard=mode == "hard")
        truth = expected_ids(labels)
        found = detected_ids(transfers)
        examples(mode, seed, labels, truth["all"], found, samples)
        for key, count in counts.items():
            actual, predicted = truth[key], found[key]
            count.update(tp=len(actual & predicted), fp=len(predicted - actual),
                         fn=len(actual - predicted))
    return [metrics(mode, key, count) for key, count in counts.items()]


def metrics(mode: str, scheme: str, count: Counter) -> dict:
    """Оставляет метрику неопределённой при нулевом знаменателе."""
    tp = count["tp"]
    predicted, positive = tp + count["fp"], tp + count["fn"]
    return dict(mode=mode, scheme=scheme, **count,
                precision=tp / predicted if predicted else None,
                recall=tp / positive if positive else None)


def table(frame: pd.DataFrame) -> str:
    """Формирует таблицу Markdown без дополнительных зависимостей."""
    rows = [frame.columns, ["---"] * len(frame.columns), *frame.values.tolist()]
    return "\n".join("| " + " | ".join(map(str, row)) + " |" for row in rows)


def main() -> None:
    """Пересчитывает таблицы и сохраняет пояснения из документации."""
    samples: dict[tuple, dict] = {}
    results = pd.DataFrame([row for mode in ("normal", "hard") for row in evaluate(mode, samples)])
    path = ROOT / "docs" / "metrics.md"
    results.assign(note=__doc__).to_csv(path.with_suffix(".csv"), index=False, na_rep="NA")
    for key in ("precision", "recall"):
        results[key] = results[key].map(lambda x: "—" if pd.isna(x) else f"{x:.2%}")
    marker = "<!-- metrics -->"
    intro = path.read_text(encoding="utf-8").split(marker)[0] if path.exists() else __doc__
    sections = [intro.rstrip(), marker, table(results)]
    for error in ("FN", "FP"):
        rows = [row for row in samples.values() if row["error"] == error]
        if rows:
            sections.extend([f"## {error}", table(pd.DataFrame(rows[:3]))])
    path.write_text("\n\n".join(sections) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
