"""Общие настройки тестов."""

import pytest

from trace import i18n


@pytest.fixture(autouse=True)
def strict_i18n():
    """В тестах отсутствие перевода — ошибка, а не запасная фраза."""
    i18n.set_strict(True)
    yield
    i18n.set_strict(False)
