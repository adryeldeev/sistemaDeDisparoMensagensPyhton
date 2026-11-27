"""Leitura da planilha, detecção de colunas e normalização de telefone."""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from registro import INVALIDO, PULADO_DUPLICADO, PULADO_TEM_SITE

ALIASES = {
    "nome": ["nome", "name", "title", "empresa"],
    "telefone": ["telefone", "phone", "celular", "whatsapp"],
    "site": ["site", "website"],
    "cidade": ["cidade", "city", "municipio"],
    "categoria": ["categoria", "category", "ramo", "segmento"],
}
OBRIGATORIAS = ("nome", "telefone")

DDDS_VALIDOS = {
    "11", "12", "13", "14", "15", "16", "17", "18", "19",
    "21", "22", "24", "27", "28",
    "31", "32", "33", "34", "35", "37", "38",
    "41", "42", "43", "44", "45", "46", "47", "48", "49",
    "51", "53", "54", "55",
    "61", "62", "63", "64", "65", "66", "67", "68", "69",
    "71", "73", "74", "75", "77", "79",
    "81", "82", "83", "84", "85", "86", "87", "88", "89",
    "91", "92", "93", "94", "95", "96", "97", "98", "99",
}

# Valores na coluna de site que significam "não tem site"
SITE_VAZIO = {"", "-", "--", "n/a", "na", "nao", "não", "sem site", "nenhum", "0"}


class ColunasNaoEncontradas(Exception):
    def __init__(self, faltando: list[str], encontradas: list[str]):
        self.faltando = faltando
        self.encontradas = encontradas
        super().__init__(
            f"Não encontrei a(s) coluna(s) obrigatória(s): {', '.join(faltando)}.\n"
            f"Colunas da planilha: {', '.join(map(str, encontradas)) or '(nenhuma)'}\n"
            "Nomes aceitos: "
            + "; ".join(f"{c}: {', '.join(ALIASES[c])}" for c in faltando)
        )


@dataclass
class Contato:
    linha: int
    nome: str
    telefone_original: str
    telefone: str = ""
    cidade: str = ""
    categoria: str = ""
    site: str = ""

    def variaveis(self) -> dict[str, str]:
        return {"nome": self.nome, "cidade": self.cidade, "categoria": self.categoria}


@dataclass
class Descartado:
    contato: Contato
    status: str
    motivo: str


# ---------- colunas ----------

def normalizar_nome_coluna(texto) -> str:
    texto = unicodedata.normalize("NFKD", str(texto))
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]", "", texto.lower())


def detectar_colunas(colunas) -> dict[str, str]:
    """Mapeia campo -> nome da coluna. Primeiro por nome exato, depois por prefixo
    (ex.: "Nome Fantasia" -> nome, "phoneUnformatted" -> telefone)."""
    colunas = list(colunas)
    normalizadas = [(c, normalizar_nome_coluna(c)) for c in colunas]
    achadas: dict[str, str] = {}
    usadas: set = set()
    for exato in (True, False):
        for campo, aliases in ALIASES.items():
            if campo in achadas:
                continue
            for original, norm in normalizadas:
                if original in usadas:
                    continue
                if any(norm == a if exato else norm.startswith(a) for a in aliases):
                    achadas[campo] = original
                    usadas.add(original)
                    break
    faltando = [c for c in OBRIGATORIAS if c not in achadas]
    if faltando:
        raise ColunasNaoEncontradas(faltando, colunas)
    return achadas


# ---------- telefone (RN-01) ----------

def _normalizar_um(texto: str) -> tuple[str | None, str]:
    texto = re.sub(r"\.0$", "", texto.strip())  # número lido como float: 85999998888.0
    d = re.sub(r"\D", "", texto).lstrip("0")    # tira prefixo 0 (085..., 0055...)
    if len(d) in (12, 13) and d.startswith("55"):
        d = d[2:]
    if len(d) not in (10, 11):
        return None, f"tamanho inválido ({len(d)} dígitos)"
    ddd, local = d[:2], d[2:]
    if ddd not in DDDS_VALIDOS:
        return None, f"DDD inválido ({ddd})"
    if len(local) == 8:
        if local[0] in "6789":
            local = "9" + local
        elif local[0] in "2345":
            return None, "fixo"
        else:
            return None, "número inválido"
    elif local[0] != "9":
        return None, "número inválido (9 dígitos sem começar com 9)"
    return "55" + ddd + local, ""


def normalizar_telefone(valor) -> tuple[str | None, str]:
    """Retorna (numero_normalizado, "") ou (None, motivo).
    Se a célula tiver mais de um número (separados por / ; , |), usa o primeiro celular válido."""
    texto = "" if valor is None else str(valor).strip()
    if not texto or texto.lower() == "nan":
        return None, "vazio"
    motivo_primeiro = ""
    for parte in re.split(r"[/;,|]", texto):
        if not parte.strip():
            continue
        numero, motivo = _normalizar_um(parte)
        if numero:
            return numero, ""
        motivo_primeiro = motivo_primeiro or motivo
    return None, motivo_primeiro or "vazio"


# ---------- planilha ----------

def _ler_csv(caminho: Path) -> pd.DataFrame:
    for encoding in ("utf-8-sig", "latin-1"):
        try:
            with open(caminho, encoding=encoding) as f:
                cabecalho = f.readline()
            sep = max([";", ",", "\t"], key=cabecalho.count)
            return pd.read_csv(caminho, dtype=str, keep_default_na=False, sep=sep, encoding=encoding)
        except UnicodeDecodeError:
            continue
    raise ValueError(f"Não consegui ler {caminho} (codificação desconhecida).")


def ler_planilha(caminho) -> pd.DataFrame:
    caminho = Path(caminho)
    if not caminho.exists():
        raise FileNotFoundError(f"Arquivo não encontrado: {caminho}")
    ext = caminho.suffix.lower()
    if ext in (".xlsx", ".xlsm"):
        df = pd.read_excel(caminho, dtype=str, keep_default_na=False)
    elif ext == ".csv":
        df = _ler_csv(caminho)
    else:
        raise ValueError(f"Formato não suportado: {ext} (use .csv ou .xlsx)")
    return df.fillna("")


def preparar_contatos(df: pd.DataFrame, colunas: dict[str, str],
                      incluir_com_site: bool = False) -> tuple[list[Contato], list[Descartado]]:
    """Normaliza e filtra. Retorna (válidos, descartados) na ordem da planilha."""
    validos: list[Contato] = []
    descartados: list[Descartado] = []
    primeira_linha: dict[str, int] = {}

    for i, row in enumerate(df.to_dict("records"), start=2):  # linha 1 = cabeçalho
        def campo(nome: str) -> str:
            col = colunas.get(nome)
            return str(row[col]).strip() if col is not None else ""

        c = Contato(linha=i, nome=campo("nome"), telefone_original=campo("telefone"),
                    cidade=campo("cidade"), categoria=campo("categoria"), site=campo("site"))
        if c.site.lower() in SITE_VAZIO:
            c.site = ""

        if c.site and not incluir_com_site:
            descartados.append(Descartado(c, PULADO_TEM_SITE, c.site))
            continue
        numero, motivo = normalizar_telefone(c.telefone_original)
        if not numero:
            descartados.append(Descartado(c, INVALIDO, motivo))
            continue
        c.telefone = numero
        if numero in primeira_linha:
            descartados.append(Descartado(c, PULADO_DUPLICADO,
                                          f"repetido na planilha (linha {primeira_linha[numero]})"))
            continue
        primeira_linha[numero] = i
        validos.append(c)
    return validos, descartados
