"""Все пороги и веса проекта. У каждого числа указано, почему оно такое."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Config:
    """Настройки анализа."""

    # Ниже 40 признаков слишком мало, чтобы тратить время аналитика.
    level_medium: int = 40
    # С 70 операцию стоит проверить первой; такой балл даёт только найденная схема.
    level_high: int = 70

    # Временно, для примера в rules.find_cases: три строки уже выглядят как цепочка.
    example_rows: int = 3
    # Временно: балл примера выше level_high, чтобы интерфейс показал высокий риск.
    example_score: int = 90


DEFAULT = Config()
