"""Проверки объяснения счёта с поддельным ответом модели, без настоящей Ollama."""

import json
import re
from io import BytesIO
from pathlib import Path
from urllib.error import URLError

import pytest
from streamlit.testing.v1 import AppTest

from trace import assistant
from trace.assistant import explain, facts, is_valid
from trace.i18n import LANGS, t
from trace.load import load_csv
from trace.models import Analysis
from trace.pipeline import analyze

ROOT = Path(__file__).resolve().parents[1]
EVIL = "<img src=x onerror=alert(1)>"


@pytest.fixture(scope="module")
def analysis() -> Analysis:
    """Один раз считает баллы исходного файла."""
    return analyze(load_csv(ROOT / "data" / "transactions.csv").df)


@pytest.fixture
def data(analysis: Analysis) -> dict:
    """Факты о первом счёте самого рискованного дела."""
    case = analysis.cases[0]
    return facts(analysis, case, case.start_account, "ru")


def good(data: dict) -> str:
    """Составляет честный ответ только из фактов."""
    row = data["transactions"][0]
    return (f"Счёт {data['account']} получил балл {data['score']} из 100. "
            f"Операция {row['id']} на {row['amount']} похожа на часть схемы. "
            f"Деньги отправил счёт {row['sender']}. Возможно, это общая покупка. "
            "Решение принимает аналитик.")


def split(answer: str) -> dict[str, str]:
    """Раскладывает ответ по полям схемы, лишние предложения попадают в последнее."""
    pieces = re.split(r"(?<=\.) ", answer, maxsplit=len(assistant._PARTS) - 1)
    return dict(zip(assistant._PARTS, pieces))


class FakeOllama:
    """Запоминает запросы и отдаёт заданный ответ или ошибку."""

    def __init__(self, answer: str | Exception) -> None:
        """Принимает текст ответа или исключение."""
        self.answer = answer
        self.requests: list[dict] = []

    def open(self, request, timeout):
        """Заменяет отправку запроса."""
        self.requests.append({"url": request.full_url, "timeout": timeout,
                              **json.loads(request.data)})
        if isinstance(self.answer, Exception):
            raise self.answer
        content = json.dumps(split(self.answer), ensure_ascii=False)
        return BytesIO(json.dumps({"message": {"content": content}}).encode())


@pytest.fixture
def ollama(monkeypatch):
    """Подменяет Ollama и возвращает подделку."""

    def install(answer: str | Exception) -> FakeOllama:
        fake = FakeOllama(answer)
        monkeypatch.setattr(assistant, "_OPENER", fake)
        return fake

    return install


def test_facts_are_computed_values_only(analysis: Analysis, data: dict) -> None:
    """В фактах балл из analysis и операции только этого дела."""
    case = analysis.cases[0]
    scores = analysis.account_scores.set_index("account").risk_score
    assert data["score"] == scores[case.start_account]
    assert [row["id"] for row in data["transactions"]] == case.tx_ids
    foreign = set(analysis.df.transaction_id) - set(case.tx_ids)
    assert not any(tx_id in json.dumps(data) for tx_id in foreign)


def test_neighbors_are_direct(analysis: Analysis) -> None:
    """Соседи — ровно счета с прямыми переводами, в список входят самые крупные."""
    df = analysis.df
    for case in analysis.cases:
        for account in case.roles:
            found = facts(analysis, case, account, "ru")
            near = set(df[df.sender_account == account].receiver_account)
            near |= set(df[df.receiver_account == account].sender_account)
            assert found["neighbors_total"] == len(near - {account})
            assert {row["account"] for row in found["neighbors"]} <= near - {account}
            assert len(found["neighbors"]) <= assistant.MAX_NEIGHBORS


def test_good_answer(data: dict, ollama) -> None:
    """Честный ответ показан как текст модели, параметры запроса верны."""
    fake = ollama(good(data))
    result = explain(data, "ru")
    assert result.by_ai and result.text == good(data)
    request = fake.requests[0]
    assert request["url"] == "http://127.0.0.1:11434/api/chat"
    assert (request["model"], request["timeout"]) == ("qwen3:4b", 60)
    assert request["stream"] is False and request["think"] is False
    assert request["options"]["temperature"] == 0
    assert json.loads(request["messages"][1]["content"]) == data


@pytest.mark.parametrize("extra", [
    "Ещё есть операция T999999.",
    "Ещё есть операция TX-7.",
    "Деньги ушли на счёт ACC9999.",
    "Деньги ушли на счёт АСС9999.",  # Кириллица вместо латиницы.
    "Всего прошло 123 456 789 ₸.",
    "Всего прошло 100 ₸.",  # 100 есть в шкале балла, но такой суммы нет.
    "Всего прошло 5 тысяч тенге.",
    "Всего прошло 123456789.",
    "Владелец — мошенник.",
    "Владелец ВИНОВЕН.",
    "Счёт надо заблокировать.",
    "Правильный балл 15.",
])
def test_bad_answer_is_hidden(data: dict, ollama, extra: str) -> None:
    """Выдумка, обвинение или другой балл заменяют ответ справкой без ИИ."""
    fake = ollama(f"{good(data)} {extra}")
    assert assistant._ask(data, "ru") == f"{good(data)} {extra}"  # Отвергает проверка, не форма.
    result = explain(data, "ru")
    assert len(fake.requests) == 2
    assert not result.by_ai
    assert result.text == assistant.summary(data, "ru")


def test_transaction_id_is_required(data: dict) -> None:
    """Без ссылки на операцию ответ не показывается, даже если он пуст."""
    assert is_valid(good(data), data)
    assert not is_valid(good(data).replace(data["transactions"][0]["id"], ""), data)
    assert not is_valid("", data)


@pytest.mark.parametrize("error", [
    TimeoutError("timed out"),
    URLError(ConnectionRefusedError()),
])
def test_no_ollama(data: dict, ollama, error: Exception) -> None:
    """Таймаут и выключенная Ollama дают справку, а не ошибку."""
    ollama(error)
    result = explain(data, "ru")
    assert not result.by_ai
    assert data["account"] in result.text and data["transactions"][0]["id"] in result.text


@pytest.mark.parametrize("body", [b"", b"[]", b"{}", b'{"message": {"content": "text"}}',
                                  b'{"message": {"content": "[1]"}}',
                                  b'{"message": {"content": "{\\"who\\": 1}"}}'])
def test_broken_response(data: dict, monkeypatch, body: bytes) -> None:
    """Ответ не по форме тоже даёт справку."""
    fake = FakeOllama("")
    fake.open = lambda request, timeout: BytesIO(body)
    monkeypatch.setattr(assistant, "_OPENER", fake)
    assert not explain(data, "ru").by_ai


def test_repeated_or_cut_sentence(data: dict) -> None:
    """Повтор одного абзаца и оборванное предложение не считаются ответом."""
    parts = split(good(data))
    assert assistant._join(parts) == good(data)
    assert assistant._join(parts | {"decision": parts["decision"].rstrip(".")}) == good(data)
    cut = "а" * assistant.MAX_SENTENCE
    for broken in (parts | {"why": parts["who"]}, parts | {"why": cut}, parts | {"why": ""}):
        with pytest.raises(ValueError):
            assistant._join(broken)


def test_kazakh_never_asks_model(analysis: Analysis, ollama) -> None:
    """На казахском модель не вызывается ни для одного счёта в делах."""
    fake = ollama("текст")
    for case in analysis.cases:
        for account in case.roles:
            result = explain(facts(analysis, case, account, "kk"), "kk")
            assert not result.by_ai and account in result.text
    assert not fake.requests


def open_route(analysis: Analysis, lang: str, **extra) -> AppTest:
    """Открывает экран «Маршрут» на первом деле."""
    case = analysis.cases[0]
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30)
    state = dict(lang=lang, analysis=analysis, section="route", case_id=case.id, marks={},
                 notes={case.id: "SECRET"}, step=len(case.tx_ids), account=case.start_account)
    for key, value in (state | extra).items():
        app.session_state[key] = value
    return app.run()


def page(app: AppTest) -> str:
    """Собирает разметку экрана."""
    return "".join(item.proto.body for item in app.get("html"))


@pytest.mark.parametrize("lang", LANGS)
def test_button_shows_rules_without_ollama(analysis: Analysis, ollama, lang: str) -> None:
    """Без Ollama экран работает и честно подписывает источник."""
    ollama(URLError(ConnectionRefusedError()))
    app = open_route(analysis, lang)
    assert t("explain.by_rules", lang) not in page(app)
    app.button(key="explain").click().run()
    assert not app.exception
    assert t("explain.by_rules", lang) in page(app)
    assert t("explain.by_ai", lang) not in page(app)


def test_answer_is_kept_and_note_is_not_sent(analysis: Analysis, data: dict, ollama) -> None:
    """Ответ хранится для счёта: повторный показ не вызывает модель снова."""
    fake = ollama(good(data))
    app = open_route(analysis, "ru")
    app.button(key="explain").click().run()
    assert t("explain.by_ai", "ru") in page(app)
    other = next(i for i, name in enumerate(analysis.cases[0].roles) if name != data["account"])
    own = list(analysis.cases[0].roles).index(data["account"])
    app.button(key=f"account_{other}").click().run()
    assert t("explain.by_ai", "ru") not in page(app)
    app.button(key=f"account_{own}").click().run()
    assert t("explain.by_ai", "ru") in page(app)
    app.button(key="explain").click().run()
    assert not app.exception
    assert len(fake.requests) == 1
    assert "SECRET" not in json.dumps(fake.requests)


def test_text_is_escaped(analysis: Analysis) -> None:
    """Разметка в тексте объяснения не попадает на страницу как HTML."""
    case = analysis.cases[0]
    saved = {(case.id, case.start_account, "ru"): assistant.Explanation(EVIL, True)}
    app = open_route(analysis, "ru", explanations=saved)
    assert EVIL not in page(app) and "&lt;img" in page(app)
