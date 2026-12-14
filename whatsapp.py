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
SEL_LINHA_MSG = "#main div[role='row']"                  # cada mensagem da conversa aberta
SEL_ID_MSG = "[data-id]"                                 # elemento com o id único da mensagem
SEL_PENDENTE = ('[aria-label*="Pendente"], [aria-label*="Pending"], '
                'span[data-icon="msg-time"]')            # reloginho de mensagem ainda não enviada
TXT_NUMERO_INVALIDO = re.compile(
    r"(n[úu]mero de telefone compartilhado.*inv[áa]lido|phone number shared via url is invalid"
    r"|n[ãa]o est[áa] no WhatsApp|is(n't| not) on WhatsApp)",
    re.IGNORECASE,
)
TXT_BOTAO_OK = re.compile(r"^\s*OK\s*$", re.IGNORECASE)   # botão de avisos que cobrem a conversa

PASTA_FALHAS = Path(__file__).resolve().parent / "falhas"   # prints das falhas, para diagnóstico

URL_BASE = "https://web.whatsapp.com"
URL_ENVIO = URL_BASE + "/send?phone={numero}"

TIMEOUT_LOGIN_S = 180       # tempo para escanear o QR code
TIMEOUT_CHAT_MS = 30_000    # tempo para a conversa abrir
TIMEOUT_CONFIRMA_S = 15     # tempo para a mensagem aparecer no chat
TIMEOUT_PENDENTE_MS = 20_000
ATRASO_TECLA_S = (0.03, 0.08)


PRONTO = "PRONTO"  # modo assistido: mensagem escrita, esperando a pessoa enviar


class ErroEnvio(Exception):
    pass


def _normalizar(texto: str) -> str:
    """Compara textos ignorando diferenças de espaços e quebras de linha."""
    return " ".join(texto.split())


class WhatsApp:
    def __init__(self, perfil_dir: Path):
        self.perfil_dir = Path(perfil_dir)
        self._pw = None
        self._ctx = None
        self.page = None

    def __enter__(self) -> "WhatsApp":
        self._pw = sync_playwright().start()
        self._id_antes = None
        try:
            self._ctx = self._pw.chromium.launch_persistent_context(
                str(self.perfil_dir),
                headless=False,
                no_viewport=True,
                handle_sigint=False,  # Ctrl+C é tratado pelo disparador, não fecha o navegador
                args=["--start-maximized"],
            )
        except PlaywrightError as e:
            self._pw.stop()
            raise RuntimeError("Não consegui abrir o navegador. Outra execução do disparador "
                               f"pode estar usando o WhatsApp agora. ({str(e).splitlines()[0]})") from None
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

    def enviar(self, numero: str, texto: str, valores: dict | None = None) -> tuple[str, str]:
        """Retorna (status, erro). Em caso de falha, salva um print em falhas/."""
        status, erro = self._enviar(numero, texto)
        if status == FALHOU and self.ativo:
            try:
                PASTA_FALHAS.mkdir(exist_ok=True)
                self.page.screenshot(path=str(PASTA_FALHAS / f"{time.strftime('%Y-%m-%d_%H%M%S')}_{numero}.png"))
            except PlaywrightError:
                pass
        return status, erro

    def _abrir_conversa(self, numero: str, caixa, invalido) -> bool:
        """Abre a conversa; se não carregar, recarrega uma vez."""
        for _ in range(2):
            self.page.goto(URL_ENVIO.format(numero=numero), wait_until="domcontentloaded")
            try:
                caixa.or_(invalido).first.wait_for(state="visible", timeout=TIMEOUT_CHAT_MS)
                return True
            except PlaywrightTimeout:
                continue
        return False

    def _enviar(self, numero: str, texto: str) -> tuple[str, str]:
        try:
            caixa = self.page.locator(SEL_CAIXA_TEXTO).first
            invalido = self.page.get_by_text(TXT_NUMERO_INVALIDO).first
            if not self._abrir_conversa(numero, caixa, invalido):
                return FALHOU, "timeout: a conversa não abriu (2 tentativas de 30 s)"
            if invalido.is_visible():
                return SEM_WHATSAPP, "número sem WhatsApp"

            self.page.wait_for_timeout(1500)  # deixa o histórico da conversa carregar
            self._fechar_avisos()
            antes = self._id_ultima_mensagem()
            esperado = _normalizar(texto)

            # Apaga rascunho que tenha ficado de uma tentativa anterior
            if not self._limpar_caixa(caixa):
                return FALHOU, "não consegui limpar a caixa de texto; nada foi enviado"
            self._digitar(texto)
            if self._texto_caixa(caixa) != esperado:
                # 2ª tentativa: insere cada linha de uma vez, sem tecla a tecla
                if not self._limpar_caixa(caixa):
                    return FALHOU, "não consegui limpar a caixa de texto; nada foi enviado"
                self._inserir(texto)
                if self._texto_caixa(caixa) != esperado:
                    digitado = self._texto_caixa(caixa)
                    self._limpar_caixa(caixa)
                    return FALHOU, f"texto na caixa não confere com a mensagem; nada foi enviado ({digitado[:60]!r})"
            self.page.keyboard.press("Enter")
            self._confirmar(antes, texto, caixa)
            return ENVIADO, ""
        except ErroEnvio as e:
            return FALHOU, str(e)
        except PlaywrightTimeout as e:
            return FALHOU, "timeout: " + str(e).splitlines()[0]
        except PlaywrightError as e:
            return FALHOU, str(e).splitlines()[0]

    def _fechar_avisos(self) -> bool:
        """Fecha avisos que cobrem a conversa (ex.: 'IA da Meta' com botão OK)."""
        botao = self.page.get_by_role("button", name=TXT_BOTAO_OK).first
        if botao.is_visible():
            botao.click()
            self.page.wait_for_timeout(800)
            return True
        return False

    # ---------- modo assistido: o script escreve, a pessoa envia ----------

    def preparar(self, numero: str, texto: str) -> tuple[str, str]:
        """Abre a conversa e deixa a mensagem escrita na caixa, SEM enviar.
        Retorna (PRONTO, "") ou (SEM_WHATSAPP/FALHOU, erro)."""
        try:
            caixa = self.page.locator(SEL_CAIXA_TEXTO).first
            invalido = self.page.get_by_text(TXT_NUMERO_INVALIDO).first
            if not self._abrir_conversa(numero, caixa, invalido):
                return FALHOU, "timeout: a conversa não abriu (2 tentativas de 30 s)"
            if invalido.is_visible():
                return SEM_WHATSAPP, "número sem WhatsApp"
            self.page.wait_for_timeout(1500)
            self._fechar_avisos()
            self._id_antes = self._id_ultima_mensagem()
            if not self._limpar_caixa(caixa):
                return FALHOU, "não consegui limpar a caixa de texto"
            self._inserir(texto)
            if self._texto_caixa(caixa) != _normalizar(texto):
                self._limpar_caixa(caixa)
                return FALHOU, "não consegui escrever a mensagem na caixa"
            self.page.bring_to_front()
            return PRONTO, ""
        except PlaywrightError as e:
            return FALHOU, str(e).splitlines()[0]

    def foi_enviada(self) -> bool:
        """True quando surgiu uma mensagem nova na conversa e a caixa ficou vazia."""
        try:
            self._fechar_avisos()  # aviso da IA da Meta pode aparecer no Enter
            id_agora = self._id_ultima_mensagem()
            if not id_agora or id_agora == self._id_antes:
                return False
            return self._texto_caixa(self.page.locator(SEL_CAIXA_TEXTO).first) == ""
        except PlaywrightError:
            return False

    def descartar_rascunho(self) -> None:
        """Apaga a mensagem escrita, para não ficar rascunho na conversa."""
        try:
            self._limpar_caixa(self.page.locator(SEL_CAIXA_TEXTO).first)
        except PlaywrightError:
            pass

    def _texto_caixa(self, caixa) -> str:
        return _normalizar(caixa.inner_text(timeout=5000))

    def _limpar_caixa(self, caixa) -> bool:
        caixa.click()
        self.page.keyboard.press("Control+A")
        self.page.keyboard.press("Delete")
        self.page.wait_for_timeout(300)
        return self._texto_caixa(caixa) == ""

    def _inserir(self, texto: str) -> None:
        for i, linha in enumerate(texto.split("\n")):
            if i:
                self.page.keyboard.press("Shift+Enter")
            if linha:
                self.page.keyboard.insert_text(linha)
            self.page.wait_for_timeout(200)

    def _digitar(self, texto: str) -> None:
        for i, linha in enumerate(texto.split("\n")):
            if i:
                self.page.keyboard.press("Shift+Enter")
            for caractere in linha:
                self.page.keyboard.type(caractere)
                time.sleep(random.uniform(*ATRASO_TECLA_S))

    def _id_ultima_mensagem(self) -> str | None:
        ultima = self.page.locator(SEL_LINHA_MSG).last.locator(SEL_ID_MSG).first
        try:
            return ultima.get_attribute("data-id", timeout=1000)
        except PlaywrightTimeout:
            return None  # conversa nova, sem mensagens

    def _confirmar(self, id_antes: str | None, texto: str, caixa) -> None:
        """Confirma que surgiu uma mensagem nova no fim da conversa contendo o início do texto."""
        trecho = next((l.strip() for l in texto.split("\n") if l.strip()), "")[:30]
        esperado = _normalizar(texto)
        ultima = self.page.locator(SEL_LINHA_MSG).last
        limite = time.monotonic() + TIMEOUT_CONFIRMA_S
        reenvios = 0
        while True:
            # Um aviso pode ter aparecido no Enter e impedido o envio. Fecha e, se o texto
            # ainda estiver na caixa (ou seja, não saiu), aperta Enter de novo.
            if reenvios < 2 and self._fechar_avisos():
                if self._texto_caixa(caixa) == esperado:
                    caixa.click()
                    self.page.keyboard.press("End")
                    self.page.keyboard.press("Enter")
                    reenvios += 1
                    limite = time.monotonic() + TIMEOUT_CONFIRMA_S
            id_agora = self._id_ultima_mensagem()
            if id_agora and id_agora != id_antes:
                try:
                    if trecho in ultima.inner_text(timeout=1000):
                        break
                except PlaywrightTimeout:
                    pass
            if time.monotonic() > limite:
                raise ErroEnvio("a mensagem não apareceu no chat depois do Enter")
            self.page.wait_for_timeout(500)
        # Já apareceu no chat: espera o reloginho sumir, mas não falha por isso
        try:
            ultima.locator(SEL_PENDENTE).first.wait_for(state="detached", timeout=TIMEOUT_PENDENTE_MS)
        except PlaywrightTimeout:
            pass
