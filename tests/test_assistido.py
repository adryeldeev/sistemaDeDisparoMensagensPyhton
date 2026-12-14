"""Fluxo do modo assistido com um WhatsApp falso (sem navegador)."""
import builtins
import sys
import time
import types
from collections import Counter

import pytest

import disparador
from config import FUSO
from contatos import Contato
from registro import DESCARTADO, ENVIADO, SEM_WHATSAPP, Registro


class FakeWhatsApp:
    """'Envia' quando o contato está em `enviar`; os outros esperam comando do terminal."""
    atual = None
    rascunhos_apagados = []

    def __init__(self, perfil_dir, enviar=(), sem_whatsapp=()):
        self.enviar, self.sem_whatsapp, self.ativo = set(enviar), set(sem_whatsapp), True

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        pass

    def entrar(self):
        pass

    def preparar(self, numero, texto):
        FakeWhatsApp.atual = numero
        if numero in self.sem_whatsapp:
            return SEM_WHATSAPP, "número sem WhatsApp"
        self._desde = time.monotonic()
        return "PRONTO", ""

    def foi_enviada(self):
        return FakeWhatsApp.atual in self.enviar and time.monotonic() - self._desde > 0.2

    def descartar_rascunho(self):
        FakeWhatsApp.rascunhos_apagados.append(FakeWhatsApp.atual)


@pytest.fixture
def ambiente(monkeypatch, tmp_path):
    def montar(enviar=(), sem_whatsapp=(), comandos=None):
        FakeWhatsApp.rascunhos_apagados = []
        modulo = types.SimpleNamespace(
            PRONTO="PRONTO",
            WhatsApp=lambda perfil: FakeWhatsApp(perfil, enviar, sem_whatsapp))
        monkeypatch.setitem(sys.modules, "whatsapp", modulo)

        pendentes_cmd = list((comandos or {}).items())

        def fake_input():
            # devolve o comando só quando o contato certo estiver aberto
            while pendentes_cmd:
                numero, cmd = pendentes_cmd[0]
                if FakeWhatsApp.atual == numero:
                    time.sleep(0.1)
                    pendentes_cmd.pop(0)
                    return cmd
                time.sleep(0.02)
            time.sleep(60)
            raise EOFError

        monkeypatch.setattr(builtins, "input", fake_input)
        cfg = types.SimpleNamespace(perfil_dir=tmp_path, intervalo_min=0)
        registro = Registro(tmp_path / "enviados.csv", FUSO)
        return cfg, registro
    return montar


def contatos(*numeros):
    return [Contato(linha=i, nome=f"Empresa {n}", telefone_original=n, telefone=n) for i, n in enumerate(numeros, 2)]


def status_por_numero(registro):
    return {l["telefone"]: l["status"] for l in registro.linhas}


def test_envia_pula_descarta_e_sai(ambiente):
    cfg, registro = ambiente(enviar={"1", "4"}, sem_whatsapp={"3"},
                             comandos={"2": "p", "5": "x", "6": "s"})
    resumo = Counter()
    disparador.assistir(cfg, ["Oi {{nome}}"], contatos("1", "2", "3", "4", "5", "6", "7"), 10, registro, resumo)

    assert status_por_numero(registro) == {"1": ENVIADO, "3": SEM_WHATSAPP, "4": ENVIADO, "5": DESCARTADO}
    assert resumo[ENVIADO] == 2 and resumo[DESCARTADO] == 1
    assert FakeWhatsApp.rascunhos_apagados == ["2", "5", "6"]   # pulado, descartado e saída limpam a caixa
    assert FakeWhatsApp.atual == "6"                            # parou antes do 7
    assert {"1", "3", "4", "5"} <= registro.ja_contatados()    # o pulado (2) volta numa próxima vez
    assert "2" not in registro.ja_contatados()


def test_respeita_a_cota(ambiente):
    cfg, registro = ambiente(enviar={"1", "2", "3"})
    disparador.assistir(cfg, ["Oi"], contatos("1", "2", "3"), 2, registro, Counter())
    assert list(status_por_numero(registro)) == ["1", "2"]
