"""Histórico de envios em enviados.csv (RN-02 e RN-04)."""
from __future__ import annotations

import csv
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ENVIADO = "ENVIADO"
FALHOU = "FALHOU"
SEM_WHATSAPP = "SEM_WHATSAPP"
INVALIDO = "INVALIDO"
PULADO_TEM_SITE = "PULADO_TEM_SITE"
PULADO_DUPLICADO = "PULADO_DUPLICADO"
DESCARTADO = "DESCARTADO"  # modo assistido: a pessoa escolheu nunca enviar para este contato

COLUNAS = ["data_hora", "telefone", "nome", "cidade", "status", "variacao", "erro"]

# Envios do --teste usam este nome: não bloqueiam contatos nem contam no limite diário.
NOME_TESTE = "[TESTE]"

# Números com estes status não são contatados de novo, em nenhuma planilha.
STATUS_JA_CONTATADO = {ENVIADO, SEM_WHATSAPP, DESCARTADO}

# Depois de tantas falhas, o número é deixado de lado
MAX_FALHAS = 3


class Registro:
    def __init__(self, caminho: Path, fuso: ZoneInfo):
        self.caminho = Path(caminho)
        self.fuso = fuso
        self.linhas: list[dict] = self._ler()

    def _ler(self) -> list[dict]:
        if not self.caminho.exists():
            return []
        with open(self.caminho, encoding="utf-8-sig", newline="") as f:
            return list(csv.DictReader(f))

    def _reais(self):
        return (l for l in self.linhas if l.get("nome") != NOME_TESTE)

    def ja_contatados(self) -> set[str]:
        """Números que não devem ser tentados de novo: já receberam, não têm WhatsApp
        ou falharam MAX_FALHAS vezes."""
        falhas: dict[str, int] = {}
        bloqueados = set()
        for l in self._reais():
            if l.get("status") in STATUS_JA_CONTATADO:
                bloqueados.add(l["telefone"])
            elif l.get("status") == FALHOU:
                falhas[l["telefone"]] = falhas.get(l["telefone"], 0) + 1
        return bloqueados | {t for t, n in falhas.items() if n >= MAX_FALHAS}

    def enviados_hoje(self, hoje: date | None = None) -> int:
        prefixo = (hoje or datetime.now(self.fuso).date()).isoformat()
        return sum(
            1 for l in self._reais()
            if l.get("status") == ENVIADO and l.get("data_hora", "").startswith(prefixo)
        )

    def ja_registrado(self, telefone: str, nome: str, status: str) -> bool:
        return any(
            l.get("telefone") == telefone and l.get("nome") == nome and l.get("status") == status
            for l in self.linhas
        )

    def registrar(self, telefone: str, nome: str, cidade: str, status: str,
                  variacao: int | str = "", erro: str = "") -> None:
        linha = {
            "data_hora": datetime.now(self.fuso).strftime("%Y-%m-%d %H:%M:%S"),
            "telefone": telefone,
            "nome": nome,
            "cidade": cidade,
            "status": status,
            "variacao": variacao,
            "erro": " ".join(str(erro).split())[:300],
        }
        novo = not self.caminho.exists() or self.caminho.stat().st_size == 0
        # utf-8-sig no arquivo novo para o Excel abrir com acentos certos
        with open(self.caminho, "a", encoding="utf-8-sig" if novo else "utf-8", newline="") as f:
            escritor = csv.DictWriter(f, fieldnames=COLUNAS)
            if novo:
                escritor.writeheader()
            escritor.writerow(linha)
        self.linhas.append(linha)
