"""Проверки словарей и показа значений на двух языках."""

import json
from datetime import datetime, timedelta
from string import Formatter

import pytest

from trace import i18n
from trace.i18n import FILES, LANGS, LOCALES, TranslationError, msg, plural, t
from trace.models import LEVELS, ROLES, SCHEMES, Msg


def read(lang, name):
    """Читает словарь и не даёт одному ключу встретиться в файле дважды."""

    def unique(pairs):
        keys = [key for key, _ in pairs]
        assert len(keys) == len(set(keys)), f"повтор ключа в {lang}/{name}.json"
        return dict(pairs)

    text = (LOCALES / lang / f"{name}.json").read_text(encoding="utf-8")
    return json.loads(text, object_pairs_hook=unique)


def forms(value):
    """Все варианты фразы: одна строка или формы one, few, many."""
    return list(value.values()) if isinstance(value, dict) else [value]


def fields(phrase):
    """Параметры фразы вместе с форматом, например ('amount', 'money')."""
    return {(name, spec) for _, name, spec, _ in Formatter().parse(phrase) if name is not None}


@pytest.mark.parametrize("name", FILES)
def test_same_keys(name):
    assert read("ru", name).keys() == read("kk", name).keys()


@pytest.mark.parametrize("name", FILES)
def test_same_params(name):
    ru, kk = read("ru", name), read("kk", name)
    for key in ru.keys() & kk.keys():
        variants = [fields(phrase) for phrase in forms(ru[key]) + forms(kk[key])]
        assert all(variant == variants[0] for variant in variants), key


@pytest.mark.parametrize("lang", LANGS)
@pytest.mark.parametrize("name", FILES)
def test_no_empty_values(lang, name):
    for key, value in read(lang, name).items():
        assert forms(value), key
        assert all(isinstance(p, str) and p.strip() for p in forms(value)), key


@pytest.mark.parametrize("name", FILES)
def test_plural_forms(name):
    for key, value in read("ru", name).items():
        if isinstance(value, dict):
            assert set(value) == {"one", "few", "many"}, key
            assert ("n", "") in fields(value["many"]), key
    assert all(isinstance(value, str) for value in read("kk", name).values())


@pytest.mark.parametrize("lang", LANGS)
def test_key_lives_in_one_file(lang):
    keys = [key for name in FILES for key in read(lang, name)]
    assert len(keys) == len(set(keys))


@pytest.mark.parametrize("lang", LANGS)
def test_all_codes_translated(lang):
    codes = [f"scheme.{x}" for x in SCHEMES] + [f"level.{x}" for x in LEVELS]
    for code in codes + [f"role.{x}" for x in ROLES]:
        assert t(code, lang)


@pytest.mark.parametrize("lang", LANGS)
def test_money(lang):
    assert i18n.money(752000, lang) == "752 000 ₸"
    assert i18n.money(500, lang) == "500 ₸"


@pytest.mark.parametrize(
    "value, ru, kk",
    [
        (78, "1 ч 18 мин", "1 сағ 18 мин"),
        (timedelta(minutes=78), "1 ч 18 мин", "1 сағ 18 мин"),
        (25, "25 мин", "25 мин"),
        (120, "2 ч", "2 сағ"),
        (59.7, "1 ч", "1 сағ"),
    ],
)
def test_duration(value, ru, kk):
    assert (i18n.duration(value, "ru"), i18n.duration(value, "kk")) == (ru, kk)


@pytest.mark.parametrize("value", [datetime(2026, 11, 15, 14, 12), "2026-11-15 14:12:00"])
def test_date(value):
    assert i18n.date(value, "ru") == "15 ноября"
    assert i18n.date(value, "kk") == "15 қараша"


@pytest.mark.parametrize(
    "name, kk",
    [
        ("Актобе", "Ақтөбе"),
        ("Караганда", "Қарағанды"),
        ("Уральск", "Орал"),
        ("Астана", "Астана"),
        ("Неизвестный", "Неизвестный"),
    ],
)
def test_city(name, kk):
    assert i18n.city(name, "ru") == name
    assert i18n.city(name, "kk") == kk


def test_plural():
    expected = {1: "one", 2: "few", 5: "many", 11: "many", 12: "many", 21: "one", 0: "many"}
    assert {n: plural(n) for n in expected} == expected


def test_msg():
    count = Msg("reason.chain.count", {"n": 4, "span": 78})
    assert msg(count, "ru") == "4 перевода подряд за 1 ч 18 мин"
    assert msg(count, "kk") == "1 сағ 18 мин ішінде қатарынан 4 аударым"
    top = Msg("reason.struct.top", {"amount": 99900, "limit": 100000})
    assert msg(top, "ru") == "Самый крупный перевод 99 900 ₸, порог 100 000 ₸"
    assert msg(top, "kk") == "Ең ірі аударым 99 900 ₸, шек 100 000 ₸"
    start = Msg("reason.night.start", {"start": datetime(2026, 11, 15, 3, 8)})
    assert msg(start, "ru") == "Первый перевод: 15 ноября, 03:08"
    assert msg(start, "kk") == "Алғашқы аударым: 15 қараша, 03:08"
    params = {"before": "Актобе", "after": "Уральск", "km": 419, "span": 18}
    move = Msg("reason.travel.move", params)
    assert msg(move, "ru") == "Актобе и Уральск: 419 км между операциями, прошло 18 мин"
    assert msg(move, "kk") == "Ақтөбе және Орал: операциялар арасы 419 км, аралығы 18 мин"


def test_strict_mode_raises():
    with pytest.raises(TranslationError):
        t("no.such.key", "ru")
    with pytest.raises(TranslationError):
        t("graph.neighbors_title", "ru")


def test_app_mode_falls_back_to_russian(monkeypatch):
    phrases = {"ru": {"x": "Счёт {account}", "p": {"one": "a", "few": "b", "many": "c"}}, "kk": {}}
    monkeypatch.setattr(i18n, "catalog", lambda lang: phrases.get(lang, {}))
    i18n.set_strict(False)
    assert t("x", "kk", account="0001") == "Счёт 0001"
    assert t("x", "kk") == "Счёт {account}"
    assert t("p", "ru") == "c"
    assert t("no.such.key", "kk") == "no.such.key"
