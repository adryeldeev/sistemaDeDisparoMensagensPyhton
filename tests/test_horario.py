from datetime import datetime, time

import pytest

import config
from disparador import dentro_do_horario


def test_parse_janelas():
    assert config.parse_janelas("08:00-12:00, 14:00-16:00") == [
        (time(8, 0), time(12, 0)), (time(14, 0), time(16, 0)),
    ]
    assert config.parse_janelas("8:30-18:00") == [(time(8, 30), time(18, 0))]


@pytest.mark.parametrize("texto", ["12:00-08:00", "", "08:00", "aa-bb"])
def test_parse_janelas_invalidas(texto):
    with pytest.raises(ValueError):
        config.parse_janelas(texto)


class Cfg:
    janelas = config.parse_janelas("08:00-12:00,14:00-16:00")


@pytest.mark.parametrize("quando, esperado", [
    (datetime(2026, 11, 27, 8, 0), True),     # sexta
    (datetime(2026, 11, 27, 11, 59), True),
    (datetime(2026, 11, 27, 12, 0), False),   # almoço
    (datetime(2026, 11, 27, 13, 30), False),
    (datetime(2026, 11, 27, 14, 0), True),
    (datetime(2026, 11, 27, 16, 0), False),
    (datetime(2026, 11, 27, 7, 59), False),
    (datetime(2026, 11, 28, 9, 0), False),    # sábado
    (datetime(2026, 11, 30, 9, 0), True),     # segunda
])
def test_dentro_do_horario(quando, esperado):
    assert dentro_do_horario(Cfg, quando) is esperado
