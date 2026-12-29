"""Объяснение одного счёта: местная ИИ-модель или готовые фразы по тем же фактам.

Модель ничего не считает: она получает готовые числа из analysis, а её ответ
показывается, только если в нём нет чужих номеров, сумм и обвинений.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from http.client import HTTPException
from typing import Any
from urllib.request import ProxyHandler, Request, build_opener

import pandas as pd

from trace.i18n import date, money, msg, t
from trace.models import Analysis, Case

URL = "http://127.0.0.1:11434/api/chat"  # Только этот компьютер: данные не уходят в сеть.
MODEL = "qwen3:4b"  # Помещается в память обычного ноутбука и пишет по-русски.
AI_LANG = "ru"  # По-казахски небольшая модель пишет с ошибками, там всегда готовые фразы.
TIMEOUT = 60  # Секунд: дольше аналитик ждать не станет, а загрузка модели успевает.
CONTEXT = 8192  # Токенов: самое большое дело с запасом, иначе Ollama молча обрежет факты.
MAX_TOKENS = 700  # Пяти предложениям хватает; без предела модель может писать до таймаута.
MAX_SENTENCE = 300  # Знаков: две-три строки на экране, фразы из словаря короче.
MAX_NEIGHBORS = 12  # Самые крупные связи; длинный список небольшая модель путает.

# Ответ по схеме, одно предложение на поле. Без неё qwen3:4b и при think=false
# пишет в ответ свои рассуждения, а в свободном списке повторяет один абзац.
_PARTS = ("who", "why", "operation", "ordinary", "decision")
_FORMAT = {
    "type": "object",
    "properties": {part: {"type": "string", "maxLength": MAX_SENTENCE} for part in _PARTS},
    "required": list(_PARTS),
}

Facts = dict[str, Any]

# Системный прокси отключён, чтобы факты не ушли через него с этого компьютера.
_OPENER = build_opener(ProxyHandler({}))

# Части слов, по которым ответ отбрасывается: обвинения и слова, запрещённые в интерфейсе.
_BANNED = ("мошен", "винов", "преступ", "заблокир")
_NUMBER = r"(?<![\w.,])(?:\d{1,3}(?:[ \u00a0\u202f]\d{3})+|\d+)(?!\d)"
_MONEY = re.compile(rf"({_NUMBER})\s*(?:₸|тенге\b|тг\b|kzt\b)", re.IGNORECASE)
_ROUNDED = re.compile(r"\b(?:тыс|млн|млрд|миллион|миллиард)", re.IGNORECASE)
_SCORE = re.compile(r"\bбалл(?!ов)\w*[^\d.]{0,20}(\d+)|(\d+)\s*балл", re.IGNORECASE)


@dataclass
class Explanation:
    """Текст для экрана и его источник: ИИ-модель или готовые фразы."""

    text: str
    by_ai: bool


# --- Факты -----------------------------------------------------------------


def facts(analysis: Analysis, case: Case, account: str, lang: str) -> Facts:
    """Собирает о счёте только уже посчитанное, без заметки и остального файла."""
    scores = analysis.account_scores
    row = scores[scores["account"] == account].iloc[0]
    neighbors = _neighbors(analysis.df, account)
    return {
        "account": account,
        "score": int(row["risk_score"]),
        "level": t(f"level.{row['level']}", lang),
        "role": t(f"role.{case.roles[account]}", lang),
        "scheme": t(f"scheme.{case.scheme}", lang),
        "account_reasons": [msg(reason, lang) for reason in row["reasons"]],
        "case_reasons": [msg(reason, lang) for reason in case.reasons],
        "innocent": msg(case.innocent, lang),
        "neighbors_total": len(neighbors),
        "neighbors": [
            {"account": name, "received_from": money(got, lang), "sent_to": money(sent, lang)}
            for name, got, sent in neighbors[:MAX_NEIGHBORS]
        ],
        "transactions": _transactions(analysis.df, case, lang),
    }


def _neighbors(df: pd.DataFrame, account: str) -> list[tuple[str, float, float]]:
    """Находит прямые связи счёта: сколько от них получено и сколько им отправлено."""
    incoming = df[df["receiver_account"] == account].groupby("sender_account")["amount"].sum()
    outgoing = df[df["sender_account"] == account].groupby("receiver_account")["amount"].sum()
    names = (set(incoming.index) | set(outgoing.index)) - {account}
    rows = [(name, incoming.get(name, 0), outgoing.get(name, 0)) for name in names]
    return sorted(rows, key=lambda row: (-row[1] - row[2], row[0]))


def _transactions(df: pd.DataFrame, case: Case, lang: str) -> list[dict[str, str]]:
    """Перечисляет операции дела в том порядке, в котором они стоят в деле."""
    rows = df.set_index("transaction_id", drop=False).loc[case.tx_ids]
    return [
        {
            "id": row.transaction_id,
            "time": f"{date(row.timestamp, lang)}, {row.timestamp:%H:%M}",
            "sender": row.sender_account,
            "receiver": row.receiver_account,
            "amount": money(row.amount, lang),
        }
        for row in rows.itertuples(index=False)
    ]


# --- Объяснение ------------------------------------------------------------


def explain(data: Facts, lang: str) -> Explanation:
    """Возвращает проверенный ответ модели, а без него справку из готовых фраз."""
    if lang == AI_LANG:
        try:
            answer = _ask(data, lang)
        except (OSError, HTTPException, ValueError, KeyError, TypeError,
                AttributeError):
            answer = ""  # Ollama выключена, не успела или ответила не по форме.
        if is_valid(answer, data):
            return Explanation(_same_money(answer, lang), by_ai=True)
    return Explanation(summary(data, lang), by_ai=False)


def _ask(data: Facts, lang: str) -> str:
    """Отправляет факты местной модели и возвращает её текст."""
    body = {
        "model": MODEL,
        "stream": False,
        "think": False,
        "format": _FORMAT,
        "options": {"temperature": 0, "num_ctx": CONTEXT, "num_predict": MAX_TOKENS},
        "messages": [
            {"role": "system", "content": t("explain.prompt", lang)},
            {"role": "user", "content": json.dumps(data, ensure_ascii=False, indent=1)},
        ],
    }
    request = Request(URL, json.dumps(body).encode(), {"Content-Type": "application/json"})
    with _OPENER.open(request, timeout=TIMEOUT) as response:
        content = json.loads(response.read())["message"]["content"]
    return _join(json.loads(content))


def _join(parts: dict[str, str]) -> str:
    """Складывает предложения по порядку. Повтор или обрыв — ошибка формы ответа."""
    sentences = [parts[part].strip().rstrip(".") for part in _PARTS]
    cut = any(len(parts[part]) >= MAX_SENTENCE for part in _PARTS)
    if cut or not all(sentences) or len(set(sentences)) < len(sentences):
        raise ValueError("repeated, empty or cut sentence")
    return " ".join(f"{sentence}." for sentence in sentences)


def summary(data: Facts, lang: str) -> str:
    """Складывает справку из готовых фраз, по одной мысли в строке."""
    account = data["account"]
    rows = "; ".join(
        t("explain.row", lang, **row) for row in data["transactions"]
        if account in (row["sender"], row["receiver"])
    )
    reasons = "; ".join(data["account_reasons"])
    return "\n".join((
        t("explain.score", lang, account=account, score=data["score"], level=data["level"]),
        t("explain.role", lang, scheme=data["scheme"], role=data["role"]),
        t("explain.reasons", lang, reasons=reasons),
        t("explain.rows", lang, rows=rows),
        t("explain.neighbors", lang, total=data["neighbors_total"]),
        t("explain.innocent", lang, innocent=data["innocent"]),
    ))


# --- Проверка ответа -------------------------------------------------------


def is_valid(answer: str, data: Facts) -> bool:
    """Проверяет, что модель ничего не придумала, не обвиняет и ссылается на операцию."""
    lower = answer.lower()
    if any(word in lower for word in _BANNED) or _ROUNDED.search(answer):
        return False
    source = "\n".join(_texts(data))
    if not _amounts(answer) <= _amounts(source):
        return False
    ids = {row["id"] for row in data["transactions"]}
    rest, found = _cut_names(answer, _names(data))
    known, _ = _cut_names(source, _names(data))
    return (
        bool(found & ids)
        and _codes(rest) <= _codes(known) | {"id"}
        and _numbers(rest) <= _numbers(known) | {100}  # Балл пишут как «из 100».
        and _keeps_score(rest, data["score"])
    )


def _texts(value: Any) -> list[str]:
    """Собирает все значения фактов без названий полей."""
    if isinstance(value, dict):
        value = list(value.values())
    if isinstance(value, list):
        return [text for item in value for text in _texts(item)]
    return [str(value)]


def _names(data: Facts) -> set[str]:
    """Все номера операций и счетов, которые модель вправе назвать."""
    rows = data["transactions"]
    names = {row[key] for row in rows for key in ("id", "sender", "receiver")}
    return names | {data["account"]} | {row["account"] for row in data["neighbors"]}


def _cut_names(text: str, names: set[str]) -> tuple[str, set[str]]:
    """Убирает из текста известные номера целиком и возвращает, какие встретились."""
    longest = sorted(names, key=len, reverse=True)
    pattern = rf"(?<![\w-])(?:{'|'.join(map(re.escape, longest))})(?![\w-])"
    return re.sub(pattern, " | ", text), set(re.findall(pattern, text))


def _codes(text: str) -> set[str]:
    """Находит слова с латиницей или смесью букв и цифр: так выглядят номера."""
    words = re.findall(r"\w[\w-]*", text.lower())
    return {word for word in words if re.search(r"[a-z]", word)
            or (re.search(r"\d", word) and re.search(r"[^\W\d_]", word))}


def _amounts(text: str) -> set[int]:
    """Находит все суммы в тенге."""
    return {_integer(value) for value in _MONEY.findall(text)}


def _numbers(text: str) -> set[int]:
    """Находит все числа, в том числе суммы без знака валюты."""
    grouped = {_integer(value) for value in re.findall(_NUMBER, text)}
    return grouped | {int(tail) for tail in re.findall(r"(?<=\d[.,])\d+", text)}


def _integer(value: str) -> int:
    """Читает число с пробелами между тысячами."""
    return int(re.sub(r"\s", "", value))


def _keeps_score(text: str, score: int) -> bool:
    """Проверяет, что рядом со словом «балл» стоит посчитанный балл."""
    text = re.sub(r"\bиз 100\b", "", text)
    return all(int(after or before) == score for after, before in _SCORE.findall(text))


def _same_money(text: str, lang: str) -> str:
    """Приводит суммы в ответе к общему виду приложения."""
    return _MONEY.sub(lambda found: money(_integer(found[1]), lang), text)
