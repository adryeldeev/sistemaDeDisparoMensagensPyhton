import io
import json
import urllib.error

import pytest

import whatsapp_api
from registro import ENVIADO, FALHOU, SEM_WHATSAPP
from whatsapp_api import WhatsAppAPI


class Resposta(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


def api(**kw):
    return WhatsAppAPI("TOKEN", "123", "prospeccao", parametros=kw.get("parametros", ("nome",)))


def fake_urlopen(chamadas, resposta=None, erro=None):
    def _urlopen(req, timeout):
        chamadas.append(req)
        if erro:
            codigo, corpo = erro
            raise urllib.error.HTTPError(req.full_url, codigo, "erro", {}, io.BytesIO(json.dumps(corpo).encode()))
        return Resposta(json.dumps(resposta or {}).encode())
    return _urlopen


def test_exige_credenciais():
    with pytest.raises(RuntimeError, match="WHATSAPP_TOKEN"):
        WhatsAppAPI("", "123", "modelo")


def test_monta_corpo_do_modelo():
    corpo = api(parametros=("nome", "cidade")).montar_corpo("5579999999999", {"nome": " Padaria  Sol ", "cidade": "Aracaju"})
    assert corpo == {
        "messaging_product": "whatsapp", "recipient_type": "individual", "to": "5579999999999",
        "type": "template",
        "template": {"name": "prospeccao", "language": {"code": "pt_BR"},
                     "components": [{"type": "body", "parameters": [
                         {"type": "text", "text": "Padaria Sol"}, {"type": "text", "text": "Aracaju"}]}]},
    }


def test_modelo_sem_parametros():
    corpo = api(parametros=()).montar_corpo("55", {})
    assert "components" not in corpo["template"]


def test_envio_aceito(monkeypatch):
    chamadas = []
    monkeypatch.setattr(whatsapp_api.urllib.request, "urlopen",
                        fake_urlopen(chamadas, {"messages": [{"id": "wamid.X"}]}))
    assert api().enviar("5579999999999", "", {"nome": "Padaria"}) == (ENVIADO, "")
    req = chamadas[0]
    assert req.full_url == "https://graph.facebook.com/v23.0/123/messages"
    assert req.get_header("Authorization") == "Bearer TOKEN"
    assert json.loads(req.data)["template"]["components"][0]["parameters"][0]["text"] == "Padaria"


def test_parametro_vazio_nao_chama_api(monkeypatch):
    chamadas = []
    monkeypatch.setattr(whatsapp_api.urllib.request, "urlopen", fake_urlopen(chamadas))
    status, erro = api().enviar("55", "", {"nome": ""})
    assert status == FALHOU and "vazio" in erro and chamadas == []


@pytest.mark.parametrize("codigo, status, fatal", [
    (131026, SEM_WHATSAPP, False),
    (131030, FALHOU, False),     # fora da lista de teste: só este número
    (190, FALHOU, True),         # token expirado: para tudo
    (132001, FALHOU, True),      # modelo não existe: para tudo
    (131048, FALHOU, True),      # limite por spam: para tudo
])
def test_erros_da_api(monkeypatch, codigo, status, fatal):
    corpo = {"error": {"code": codigo, "message": "msg", "error_data": {"details": "det"}}}
    monkeypatch.setattr(whatsapp_api.urllib.request, "urlopen", fake_urlopen([], erro=(400, corpo)))
    canal = api()
    resultado, erro = canal.enviar("55", "", {"nome": "X"})
    assert resultado == status
    assert f"API {codigo}" in erro
    assert canal.ativo is (not fatal)
