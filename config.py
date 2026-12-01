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
    janelas: list[tuple[time, time]]
    planilha: Path | None
    arquivo_mensagens: Path
    arquivo_registro: Path
    perfil_dir: Path
    fuso: ZoneInfo = FUSO
    # "navegador" (WhatsApp Web) ou "api" (API oficial do WhatsApp Business)
    modo_envio: str = "navegador"
    api_token: str = ""
    api_phone_id: str = ""
    api_template: str = ""
    api_idioma: str = "pt_BR"
    api_parametros: tuple[str, ...] = ("nome",)
    api_versao: str = "v23.0"


def _erro(msg: str) -> None:
    sys.exit(f"Erro no .env: {msg}")


def _inteiro(nome: str, padrao: int) -> int:
    valor = os.getenv(nome, str(padrao)).strip()
    try:
        return int(valor)
    except ValueError:
        _erro(f"{nome}={valor!r} não é um número inteiro.")


def parse_janelas(texto: str) -> list[tuple[time, time]]:
    """'08:00-12:00,14:00-16:00' -> [(08:00, 12:00), (14:00, 16:00)]"""
    janelas = []
    for parte in texto.split(","):
        if not parte.strip():
            continue
        inicio, fim = (time.fromisoformat(h.strip().zfill(5)) for h in parte.split("-"))
        if inicio >= fim:
            raise ValueError(f"início depois do fim em {parte.strip()!r}")
        janelas.append((inicio, fim))
    if not janelas:
        raise ValueError("nenhum horário informado")
    return janelas


def _janelas() -> list[tuple[time, time]]:
    texto = os.getenv("HORARIOS") or f"{os.getenv('HORA_INICIO', '08:30')}-{os.getenv('HORA_FIM', '18:00')}"
    try:
        return parse_janelas(texto)
    except ValueError as e:
        _erro(f"HORARIOS={texto!r} inválido ({e}). Use o formato 08:00-12:00,14:00-16:00.")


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
        janelas=_janelas(),
        planilha=_caminho(p) if (p := os.getenv("PLANILHA", "").strip()) else None,
        arquivo_mensagens=_caminho(os.getenv("ARQUIVO_MENSAGENS", "mensagens.txt").strip()),
        arquivo_registro=BASE_DIR / "enviados.csv",
        perfil_dir=BASE_DIR / "perfil_whatsapp",
        modo_envio=os.getenv("MODO_ENVIO", "navegador").strip().lower(),
        api_token=os.getenv("WHATSAPP_TOKEN", "").strip(),
        api_phone_id=os.getenv("WHATSAPP_PHONE_ID", "").strip(),
        api_template=os.getenv("WHATSAPP_TEMPLATE", "").strip(),
        api_idioma=os.getenv("WHATSAPP_TEMPLATE_IDIOMA", "pt_BR").strip(),
        api_parametros=tuple(p.strip().lower() for p in os.getenv("WHATSAPP_TEMPLATE_PARAMETROS", "nome").split(",")
                             if p.strip()),
        api_versao=os.getenv("WHATSAPP_API_VERSAO", "v23.0").strip(),
    )
    if cfg.modo_envio not in ("navegador", "api"):
        _erro(f"MODO_ENVIO={cfg.modo_envio!r} inválido. Use navegador ou api.")
    invalidos = [p for p in cfg.api_parametros if p not in ("nome", "cidade", "categoria")]
    if invalidos:
        _erro(f"WHATSAPP_TEMPLATE_PARAMETROS tem campo desconhecido: {', '.join(invalidos)} "
              "(use nome, cidade ou categoria).")
    if cfg.intervalo_min < 0 or cfg.intervalo_min > cfg.intervalo_max:
        _erro("INTERVALO_MIN deve ser >= 0 e <= INTERVALO_MAX.")
    return cfg


def descrever_janelas(janelas: list[tuple[time, time]]) -> str:
    return " e ".join(f"{i:%H:%M}-{f:%H:%M}" for i, f in janelas)
