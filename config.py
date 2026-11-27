"""Carrega a configuração do arquivo .env."""
from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from datetime import time
from pathlib import Path
from zoneinfo import ZoneInfo

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
FUSO = ZoneInfo("America/Sao_Paulo")


@dataclass(frozen=True)
class Config:
    meu_numero_teste: str
    intervalo_min: int
    intervalo_max: int
    limite_diario: int
    hora_inicio: time
    hora_fim: time
    arquivo_mensagens: Path
    arquivo_registro: Path
    perfil_dir: Path
    fuso: ZoneInfo = FUSO


def _erro(msg: str) -> None:
    sys.exit(f"Erro no .env: {msg}")


def _inteiro(nome: str, padrao: int) -> int:
    valor = os.getenv(nome, str(padrao)).strip()
    try:
        return int(valor)
    except ValueError:
        _erro(f"{nome}={valor!r} não é um número inteiro.")


def _hora(nome: str, padrao: str) -> time:
    valor = os.getenv(nome, padrao).strip()
    try:
        h, m = valor.split(":")
        return time(int(h), int(m))
    except ValueError:
        _erro(f"{nome}={valor!r} deve estar no formato HH:MM.")


def _caminho(valor: str) -> Path:
    p = Path(valor)
    return p if p.is_absolute() else BASE_DIR / p


def carregar() -> Config:
    load_dotenv(BASE_DIR / ".env")
    cfg = Config(
        meu_numero_teste=os.getenv("MEU_NUMERO_TESTE", "").strip(),
        intervalo_min=_inteiro("INTERVALO_MIN", 45),
        intervalo_max=_inteiro("INTERVALO_MAX", 120),
        limite_diario=_inteiro("LIMITE_DIARIO", 40),
        hora_inicio=_hora("HORA_INICIO", "08:30"),
        hora_fim=_hora("HORA_FIM", "18:00"),
        arquivo_mensagens=_caminho(os.getenv("ARQUIVO_MENSAGENS", "mensagens.txt").strip()),
        arquivo_registro=BASE_DIR / "enviados.csv",
        perfil_dir=BASE_DIR / "perfil_whatsapp",
    )
    if cfg.intervalo_min < 0 or cfg.intervalo_min > cfg.intervalo_max:
        _erro("INTERVALO_MIN deve ser >= 0 e <= INTERVALO_MAX.")
    if cfg.hora_inicio >= cfg.hora_fim:
        _erro("HORA_INICIO deve ser antes de HORA_FIM.")
    return cfg
