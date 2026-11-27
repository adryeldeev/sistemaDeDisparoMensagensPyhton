"""Variações de mensagem, spintax e variáveis (RN-06)."""
from __future__ import annotations

import random
import re
from pathlib import Path

VARIAVEIS = ("nome", "cidade", "categoria")

RE_VARIAVEL = re.compile(r"\{\{\s*(\w+)\s*\}\}")
RE_SPINTAX = re.compile(r"\{([^{}]*\|[^{}]*)\}")   # só o mais interno, precisa ter "|"
RE_SEPARADOR = re.compile(r"^[ \t]*---[ \t]*$", re.MULTILINE)

_VAZIO = "\x00"   # marca onde havia uma variável vazia
_PIPE = "\x01"    # protege "|" dentro do valor de uma variável

RE_VAZIO_ANTES_PONTUACAO = re.compile(r"(?:[ \t]*\x00)+[ \t]*(?=[,.!?;:)])")
RE_VAZIO = re.compile(r"(?:[ \t]*\x00)+[ \t]*")


def carregar_variacoes(caminho) -> list[str]:
    caminho = Path(caminho)
    if not caminho.exists():
        raise FileNotFoundError(f"Arquivo de mensagens não encontrado: {caminho}")
    texto = caminho.read_text(encoding="utf-8-sig")
    variacoes = [v.strip() for v in RE_SEPARADOR.split(texto) if v.strip()]
    if not variacoes:
        raise ValueError(f"{caminho.name} não tem nenhuma mensagem.")
    for i, v in enumerate(variacoes, 1):
        desconhecidas = sorted({n.lower() for n in RE_VARIAVEL.findall(v)} - set(VARIAVEIS))
        if desconhecidas:
            raise ValueError(
                f"{caminho.name}, variação {i}: variável desconhecida "
                + ", ".join("{{" + n + "}}" for n in desconhecidas)
                + ". Use apenas {{nome}}, {{cidade}} ou {{categoria}}."
            )
    return variacoes


def aplicar_spintax(texto: str, rng: random.Random | None = None) -> str:
    rng = rng or random
    while True:
        novo = RE_SPINTAX.sub(lambda m: rng.choice(m.group(1).split("|")), texto)
        if novo == texto:
            return novo
        texto = novo


def _limpar_vazios(texto: str) -> str:
    linhas = []
    for linha in texto.split("\n"):
        if _VAZIO in linha:
            linha = RE_VAZIO_ANTES_PONTUACAO.sub("", linha)
            linha = RE_VAZIO.sub(" ", linha).strip()
        linhas.append(linha)
    return "\n".join(linhas)


def renderizar(modelo: str, valores: dict[str, str], rng: random.Random | None = None) -> str:
    def troca(m: re.Match) -> str:
        valor = " ".join(str(valores.get(m.group(1).lower()) or "").split())
        return valor.replace("|", _PIPE) if valor else _VAZIO

    texto = RE_VARIAVEL.sub(troca, modelo)
    texto = aplicar_spintax(texto, rng)
    texto = _limpar_vazios(texto)
    return texto.replace(_PIPE, "|").strip()


def montar_mensagem(variacoes: list[str], valores: dict[str, str],
                    rng: random.Random | None = None) -> tuple[int, str]:
    """Sorteia uma variação e devolve (número da variação, começando em 1, texto pronto)."""
    rng = rng or random
    indice = rng.randrange(len(variacoes))
    return indice + 1, renderizar(variacoes[indice], valores, rng)
