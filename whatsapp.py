"""Controle do WhatsApp Web via Playwright (perfil persistente)."""
from __future__ import annotations

import random
import re
import time
from pathlib import Path

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import TimeoutError as PlaywrightTimeout
from playwright.sync_api import sync_playwright

from registro import ENVIADO, FALHOU, SEM_WHATSAPP

# ---------------------------------------------------------------------------
# SELETORES: o WhatsApp Web muda o HTML de tempos em tempos.
# Quando algo parar de funcionar, ajuste somente aqui.
# ---------------------------------------------------------------------------
SEL_LOGADO = "#pane-side"                                # lista de conversas (sessão ativa)
SEL_QR = "canvas[aria-label], div[data-ref]"             # QR code da tela de login
SEL_CAIXA_TEXTO = 'footer div[contenteditable="true"]'   # caixa de digitar mensagem
SEL_MSG_SAIDA = "div.message-out"                        # balões de mensagens enviadas por mim
SEL_PENDENTE = 'span[data-icon="msg-time"]'              # reloginho de mensagem ainda não enviada
TXT_NUMERO_INVALIDO = re.compile(
    r"(n[úu]mero de telefone compartilhado.*inv[áa]lido|phone number shared via url is invalid)",
    re.IGNORECASE,
)

URL_BASE = "https://web.whatsapp.com"
URL_ENVIO = URL_BASE + "/send?phone={numero}"

TIMEOUT_LOGIN_S = 180       # tempo para escanear o QR code
TIMEOUT_CHAT_MS = 30_000    # tempo para a conversa abrir
TIMEOUT_CONFIRMA_S = 15     # tempo para a mensagem aparecer no chat
TIMEOUT_PENDENTE_MS = 20_000
ATRASO_TECLA_S = (0.03, 0.08)


class ErroEnvio(Exception):
    pass


class WhatsApp:
    def __init__(self, perfil_dir: Path):
        self.perfil_dir = Path(perfil_dir)
        self._pw = None
        self._ctx = None
        self.page = None

    def __enter__(self) -> "WhatsApp":
        self._pw = sync_playwright().start()
        self._ctx = self._pw.chromium.launch_persistent_context(
            str(self.perfil_dir),
            headless=False,
            no_viewport=True,
            handle_sigint=False,  # Ctrl+C é tratado pelo disparador, não fecha o navegador
            args=["--start-maximized"],
        )
        self.page = self._ctx.pages[0] if self._ctx.pages else self._ctx.new_page()
        return self

    def __exit__(self, *exc) -> None:
        try:
            if self.ativo:
                self.page.wait_for_timeout(3000)  # deixa a última mensagem sair
            self._ctx.close()
        except PlaywrightError:
            pass
        finally:
            self._pw.stop()

    @property
    def ativo(self) -> bool:
        return self.page is not None and not self.page.is_closed()

    def entrar(self) -> None:
        """Abre o WhatsApp Web e espera a sessão ficar ativa (QR code só na 1ª vez)."""
        self.page.goto(URL_BASE)
        logado = self.page.locator(SEL_LOGADO).first
        qr = self.page.locator(SEL_QR).first
        avisou = False
        limite = time.monotonic() + TIMEOUT_LOGIN_S
        while time.monotonic() < limite:
            if logado.is_visible():
                print("WhatsApp Web conectado.")
                return
            if not avisou and qr.is_visible():
                print(f"Escaneie o QR code no navegador (você tem {TIMEOUT_LOGIN_S // 60} min)...")
                avisou = True
            self.page.wait_for_timeout(1000)
        raise RuntimeError("Não foi possível entrar no WhatsApp Web (QR code não lido a tempo?).")

    def enviar(self, numero: str, texto: str) -> tuple[str, str]:
        """Retorna (status, erro)."""
        try:
            self.page.goto(URL_ENVIO.format(numero=numero), wait_until="domcontentloaded")
            caixa = self.page.locator(SEL_CAIXA_TEXTO).first
            invalido = self.page.get_by_text(TXT_NUMERO_INVALIDO).first
            try:
                caixa.or_(invalido).first.wait_for(state="visible", timeout=TIMEOUT_CHAT_MS)
            except PlaywrightTimeout:
                return FALHOU, "timeout: a conversa não abriu em 30 s"
            if invalido.is_visible():
                return SEM_WHATSAPP, "número sem WhatsApp"

            antes = self.page.locator(SEL_MSG_SAIDA).count()
            caixa.click()
            self._digitar(texto)
            self.page.keyboard.press("Enter")
            self._confirmar(antes)
            return ENVIADO, ""
        except ErroEnvio as e:
            return FALHOU, str(e)
        except PlaywrightTimeout as e:
            return FALHOU, "timeout: " + str(e).splitlines()[0]
        except PlaywrightError as e:
            return FALHOU, str(e).splitlines()[0]

    def _digitar(self, texto: str) -> None:
        for i, linha in enumerate(texto.split("\n")):
            if i:
                self.page.keyboard.press("Shift+Enter")
            for caractere in linha:
                self.page.keyboard.type(caractere)
                time.sleep(random.uniform(*ATRASO_TECLA_S))

    def _confirmar(self, antes: int) -> None:
        mensagens = self.page.locator(SEL_MSG_SAIDA)
        limite = time.monotonic() + TIMEOUT_CONFIRMA_S
        while mensagens.count() <= antes:
            if time.monotonic() > limite:
                raise ErroEnvio("a mensagem não apareceu no chat depois do Enter")
            self.page.wait_for_timeout(500)
        # Já apareceu no chat: espera o reloginho sumir, mas não falha por isso
        try:
            mensagens.last.locator(SEL_PENDENTE).wait_for(state="detached", timeout=TIMEOUT_PENDENTE_MS)
        except PlaywrightTimeout:
            pass
