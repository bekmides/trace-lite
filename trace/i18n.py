"""Тексты на двух языках из locales/<lang>/*.json.

В фразах можно указать, как показать значение: {amount:money}, {span:duration},
{day:date}, {city:city}. Русская фраза с числом {n} может быть объектом
с формами one, few, many; в казахском всегда одна форма, то есть обычная строка.
"""

from __future__ import annotations

import json
import logging
from datetime import date as Date
from datetime import datetime, timedelta
from functools import lru_cache
from pathlib import Path
from string import Formatter
from typing import Any

from trace.models import Msg

LANGS = ("ru", "kk")
FILES = ("core", "ui", "graph")
FALLBACK = "ru"
LOCALES = Path(__file__).resolve().parent.parent / "locales"

log = logging.getLogger(__name__)
_strict = False


class TranslationError(Exception):
    """Нет перевода или в фразу не передали нужное значение."""


def set_strict(value: bool) -> None:
    """Включает строгий режим: вместо запасной фразы будет ошибка (для тестов)."""
    global _strict
    _strict = value


@lru_cache(maxsize=None)
def catalog(lang: str) -> dict[str, Any]:
    """Читает все словари языка в один. Для неизвестного языка он пустой."""
    phrases: dict[str, Any] = {}
    if lang in LANGS:
        for name in FILES:
            text = (LOCALES / lang / f"{name}.json").read_text(encoding="utf-8")
            phrases.update(json.loads(text))
    return phrases


def t(key: str, lang: str, **params: Any) -> str:
    """Возвращает фразу по ключу и подставляет в неё значения."""
    return _render(key, lang, params)


def msg(m: Msg, lang: str) -> str:
    """Превращает код и числа из Msg в текст."""
    return _render(m.code, lang, m.params)


def plural(n: int) -> str:
    """Выбирает русскую форму: 1 дело (one), 2 дела (few), 5 дел (many)."""
    n = abs(int(n))
    if n % 10 == 1 and n % 100 != 11:
        return "one"
    if n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14):
        return "few"
    return "many"


def money(value: float, lang: str) -> str:
    """Показывает сумму с пробелами между тысячами, одинаково в обоих языках."""
    return f"{round(value):,}".replace(",", " ") + " ₸"


def duration(value: float | timedelta, lang: str) -> str:
    """Показывает длительность. Число означает минуты."""
    if isinstance(value, timedelta):
        value = value.total_seconds() / 60
    hours, minutes = divmod(round(value), 60)
    if not hours:
        return t("format.minutes", lang, minutes=minutes)
    if not minutes:
        return t("format.hours", lang, hours=hours)
    return t("format.hours_minutes", lang, hours=hours, minutes=minutes)


def date(value: Date | str, lang: str) -> str:
    """Показывает день и месяц. Принимает дату, время или строку ISO."""
    if isinstance(value, str):
        value = datetime.fromisoformat(value)
    return t("format.date", lang, day=value.day, month=t(f"month.{value.month}", lang))


def city(value: str, lang: str) -> str:
    """Показывает город. Города без перевода остаются как в файле."""
    return catalog(lang).get(f"city.{value}") or str(value)


_FORMATS = {"money": money, "duration": duration, "date": date, "city": city}


class _PhraseFormatter(Formatter):
    """str.format, который понимает {x:money}, {x:duration}, {x:date}, {x:city}."""

    def __init__(self, lang: str) -> None:
        """Запоминает язык для вложенных форматов."""
        self.lang = lang

    def format_field(self, value: Any, format_spec: str) -> str:
        """Показывает одно значение внутри фразы."""
        if format_spec in _FORMATS:
            return _FORMATS[format_spec](value, self.lang)
        return super().format_field(value, format_spec)


def _render(key: str, lang: str, params: dict[str, Any]) -> str:
    """Находит фразу и подставляет значения; вне тестов никогда не падает."""
    phrase = catalog(lang).get(key)
    if not phrase:
        _problem(f"no translation: {lang}/{key}")
        lang, phrase = FALLBACK, catalog(FALLBACK).get(key)
    if not phrase:
        return key
    try:
        if isinstance(phrase, dict):
            phrase = phrase[plural(params["n"])]
        return _PhraseFormatter(lang).vformat(phrase, (), params)
    except (KeyError, IndexError, ValueError, TypeError, AttributeError) as error:
        _problem(f"bad params: {lang}/{key}: {error!r}")
        return phrase if isinstance(phrase, str) else phrase.get("many", key)


def _problem(text: str) -> None:
    """В строгом режиме вызывает ошибку, иначе пишет предупреждение в журнал."""
    if _strict:
        raise TranslationError(text)
    log.warning(text)
