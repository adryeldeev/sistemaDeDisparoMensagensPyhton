"""Envio pela API oficial do WhatsApp Business (Cloud API da Meta).

A primeira mensagem para um contato precisa ser um MODELO aprovado pela Meta
(o texto fica cadastrado lá, não no mensagens.txt). As variáveis {{1}}, {{2}}...
do modelo são preenchidas, em ordem, com WHATSAPP_TEMPLATE_PARAMETROS (ex.: nome).
"""
from __future__ import annotations

import json
import urllib.error
import urllib.request

from registro import ENVIADO, FALHOU, SEM_WHATSAPP

URL_API = "https://graph.facebook.com/{versao}/{recurso}"
TIMEOUT_S = 30

# Erros que valem para todos os envios: a execução para, em vez de marcar todo mundo como FALHOU.
ERROS_FATAIS = {
    0: "token sem permissão",
    4: "limite de chamadas do app atingido",
    10: "permissão negada",
    100: "parâmetro inválido (confira WHATSAPP_PHONE_ID)",
    190: "token inválido ou expirado (o token temporário dura 24 h)",
    200: "permissão negada",
    368: "conta bloqueada temporariamente por violação de política",
    80007: "limite de envios da conta atingido",
    130429: "limite de envios por segundo atingido",
    131031: "conta da empresa bloqueada",
    131048: "envio limitado por spam (muitos bloqueios ou denúncias)",
    133010: "número da empresa não registrado na API",
}
EXPLICACOES = {
    131026: "não foi possível entregar (número sem WhatsApp ou app desatualizado)",
    131030: "número não está na lista de destinatários de teste do app",
    131047: "fora da janela de 24 h: use um modelo",
    131056: "muitas mensagens para o mesmo número em pouco tempo",
}
ERROS_SEM_WHATSAPP = {131026}


class ErroAPI(Exception):
    def __init__(self, codigo: int, mensagem: str, detalhes: str = ""):
        self.codigo = int(codigo or 0)
        self.mensagem = mensagem
        self.detalhes = detalhes
        super().__init__(str(self))

    @property
    def fatal(self) -> bool:
        return self.codigo in ERROS_FATAIS or 132000 <= self.codigo < 133000  # 132xxx = erros do modelo

    def __str__(self) -> str:
        explicacao = ERROS_FATAIS.get(self.codigo) or EXPLICACOES.get(self.codigo)
        if 132000 <= self.codigo < 133000:
            explicacao = "problema no modelo (nome, idioma, nº de parâmetros ou modelo pausado)"
        partes = [f"API {self.codigo}: {self.mensagem}"]
        if self.detalhes:
            partes.append(self.detalhes)
        if explicacao:
            partes.append(f"({explicacao})")
        return " - ".join(partes[:2]) + (f" {partes[2]}" if len(partes) > 2 else "")


class WhatsAppAPI:
    def __init__(self, token: str, phone_id: str, template: str, idioma: str = "pt_BR",
                 parametros: tuple[str, ...] = ("nome",), versao: str = "v23.0"):
        faltando = [n for n, v in (("WHATSAPP_TOKEN", token), ("WHATSAPP_PHONE_ID", phone_id),
                                   ("WHATSAPP_TEMPLATE", template)) if not v]
        if faltando:
            raise RuntimeError("Para MODO_ENVIO=api, preencha no .env: " + ", ".join(faltando))
        self.token = token
        self.phone_id = phone_id
        self.template = template
        self.idioma = idioma
        self.parametros = tuple(parametros)
        self.versao = versao
        self.ativo = True
        self.motivo_parada = ""

    def __enter__(self) -> "WhatsAppAPI":
        return self

    def __exit__(self, *exc) -> None:
        pass

    def _chamar(self, metodo: str, recurso: str, corpo: dict | None = None) -> dict:
        requisicao = urllib.request.Request(
            URL_API.format(versao=self.versao, recurso=recurso),
            data=json.dumps(corpo).encode("utf-8") if corpo is not None else None,
            method=metodo,
            headers={"Authorization": f"Bearer {self.token}", "Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(requisicao, timeout=TIMEOUT_S) as resposta:
                return json.load(resposta)
        except urllib.error.HTTPError as e:
            try:
                erro = json.load(e).get("error", {})
            except ValueError:
                erro = {"code": e.code, "message": f"HTTP {e.code}"}
            raise ErroAPI(erro.get("code", e.code), erro.get("message", ""),
                          (erro.get("error_data") or {}).get("details", "")) from None

    def entrar(self) -> None:
        """Confere o token e o número antes de começar."""
        try:
            info = self._chamar("GET", f"{self.phone_id}?fields=display_phone_number,verified_name,quality_rating")
        except ErroAPI as e:
            raise RuntimeError(f"Não consegui acessar a API do WhatsApp: {e}") from None
        except (urllib.error.URLError, TimeoutError) as e:
            raise RuntimeError(f"Sem conexão com a API do WhatsApp: {getattr(e, 'reason', e)}") from None
        print(f"API do WhatsApp conectada: {info.get('verified_name', '?')} "
              f"({info.get('display_phone_number', '?')}) - qualidade: {info.get('quality_rating', '?')}")

    def montar_corpo(self, numero: str, valores: dict[str, str]) -> dict:
        parametros = []
        for nome in self.parametros:
            valor = " ".join(str(valores.get(nome) or "").split())
            if not valor:
                raise ValueError(f"{{{{{nome}}}}} está vazio para este contato")
            parametros.append({"type": "text", "text": valor})
        template: dict = {"name": self.template, "language": {"code": self.idioma}}
        if parametros:
            template["components"] = [{"type": "body", "parameters": parametros}]
        return {"messaging_product": "whatsapp", "recipient_type": "individual",
                "to": numero, "type": "template", "template": template}

    def enviar(self, numero: str, texto: str = "", valores: dict[str, str] | None = None) -> tuple[str, str]:
        """Retorna (status, erro). ENVIADO aqui significa 'aceito pela API'."""
        try:
            corpo = self.montar_corpo(numero, valores or {})
        except ValueError as e:
            return FALHOU, f"parâmetro do modelo: {e}"
        try:
            self._chamar("POST", f"{self.phone_id}/messages", corpo)
        except ErroAPI as e:
            if e.fatal:
                self.ativo = False
                self.motivo_parada = str(e)
            return (SEM_WHATSAPP if e.codigo in ERROS_SEM_WHATSAPP else FALHOU), str(e)
        except (urllib.error.URLError, TimeoutError) as e:
            return FALHOU, f"sem conexão com a API: {getattr(e, 'reason', e)}"
        return ENVIADO, ""
