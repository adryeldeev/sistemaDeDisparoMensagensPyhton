"""Disparador de mensagens de prospecção pelo WhatsApp Web.

Uso:
    python disparador.py contatos.csv
    python disparador.py contatos.xlsx --limite 30
    python disparador.py contatos.csv --teste
    python disparador.py contatos.csv --simular
    python disparador.py contatos.csv --assistido  # o script escreve, você aperta Enter
"""
from __future__ import annotations

import argparse
import queue
import random
import signal
import sys
import threading
import time
from collections import Counter
from datetime import datetime

import config
from contatos import (ColunasNaoEncontradas, Contato, Descartado, detectar_colunas,
                      ler_planilha, normalizar_telefone, preparar_contatos)
from mensagens import carregar_variacoes, montar_mensagem
from registro import (DESCARTADO, ENVIADO, FALHOU, INVALIDO, NOME_TESTE, PULADO_DUPLICADO,
                      PULADO_TEM_SITE, SEM_WHATSAPP, Registro)

ENVIOS_ATE_PAUSA_LONGA = 10
MAX_FALHAS_SEGUIDAS = 3  # sinal de restrição ou problema geral: para a execução
PAUSA_LONGA_S = (300, 600)
JA_CONTATADO = "JA_CONTATADO"  # só para o resumo


class Parada:
    """1º Ctrl+C: termina depois do envio atual. 2º Ctrl+C: sai na hora."""

    def __init__(self):
        self.pedida = False

    def __call__(self, signum, frame):
        if self.pedida:
            raise KeyboardInterrupt
        self.pedida = True
        print("\n>> Ctrl+C: vou parar depois do envio atual (Ctrl+C de novo para sair já).", flush=True)


def dentro_do_horario(cfg: config.Config, agora: datetime) -> bool:
    return agora.weekday() < 5 and any(i <= agora.time() < f for i, f in cfg.janelas)


def esperar(segundos: float, parada: Parada, motivo: str) -> None:
    print(f"   ... {motivo}: {segundos:.0f}s", flush=True)
    fim = time.monotonic() + segundos
    while not parada.pedida and (resta := fim - time.monotonic()) > 0:
        time.sleep(min(1.0, resta))


def tel_fmt(numero: str) -> str:
    return f"+{numero[:2]} {numero[2:4]} {numero[4:-4]}-{numero[-4:]}" if len(numero) >= 12 else numero


def mostrar_descartados(descartados: list[Descartado]) -> None:
    if not descartados:
        return
    print(f"\nDescartados da planilha ({len(descartados)}):")
    for d in descartados:
        c = d.contato
        print(f"  linha {c.linha}: {d.status} ({d.motivo}) - {c.nome or '(sem nome)'} - {c.telefone_original}")


def registrar_descartados(registro: Registro, descartados: list[Descartado]) -> None:
    for d in descartados:
        c = d.contato
        telefone = c.telefone or c.telefone_original
        if not registro.ja_registrado(telefone, c.nome, d.status):
            registro.registrar(telefone, c.nome, c.cidade, d.status, "", d.motivo)


def imprimir_resumo(resumo: Counter, faltam: int, simulados: int | None = None) -> None:
    pulados = resumo[PULADO_TEM_SITE] + resumo[PULADO_DUPLICADO] + resumo[JA_CONTATADO]
    print("\n========== RESUMO ==========")
    if simulados is not None:
        print(f"Simulados (nada enviado): {simulados}")
    else:
        print(f"Enviados:          {resumo[ENVIADO]}")
        print(f"Falhas:            {resumo[FALHOU]}")
        print(f"Sem WhatsApp:      {resumo[SEM_WHATSAPP]}")
    print(f"Inválidos:         {resumo[INVALIDO]}")
    print(f"Pulados:           {pulados}  (tem site: {resumo[PULADO_TEM_SITE]}, "
          f"duplicados: {resumo[PULADO_DUPLICADO]}, já contatados antes: {resumo[JA_CONTATADO]})")
    if resumo[DESCARTADO]:
        print(f"Descartados por você: {resumo[DESCARTADO]}")
    print(f"Faltam na planilha: {faltam}")
    print("============================")


def modo_teste(cfg: config.Config, variacoes: list[str], contatos: list[Contato], registro: Registro) -> int:
    numero, motivo = normalizar_telefone(cfg.meu_numero_teste)
    if not numero:
        print(f"MEU_NUMERO_TESTE inválido no .env ({cfg.meu_numero_teste!r}: {motivo}).")
        return 1
    valores = contatos[0].variaveis() if contatos else {}
    n, texto = montar_mensagem(variacoes, valores)
    print(f"Modo teste: enviando a variação {n} para {tel_fmt(numero)}"
          + (f" com os dados de '{contatos[0].nome}'" if contatos else "") + ":\n")
    print("   " + texto.replace("\n", "\n   ") + "\n")

    if cfg.modo_envio == "api":
        print(f"(pela API: vai o modelo '{cfg.api_template}', não o texto acima)\n")
    with abrir_canal(cfg) as wa:
        wa.entrar()
        status, erro = wa.enviar(numero, texto, valores)
    registro.registrar(numero, NOME_TESTE, "", status, n, erro)
    print(f"Resultado: {status}" + (f" - {erro}" if erro else ""))
    return 0 if status == ENVIADO else 1


def abrir_canal(cfg: config.Config):
    """WhatsApp Web (navegador) ou API oficial, conforme MODO_ENVIO."""
    if cfg.modo_envio == "api":
        from whatsapp_api import WhatsAppAPI
        return WhatsAppAPI(cfg.api_token, cfg.api_phone_id, cfg.api_template,
                           cfg.api_idioma, cfg.api_parametros, cfg.api_versao)
    from whatsapp import WhatsApp
    return WhatsApp(cfg.perfil_dir)


def simular(cfg: config.Config, variacoes: list[str], pendentes: list[Contato], cota: int) -> int:
    print()
    selecionados = pendentes[:cota]
    for i, c in enumerate(selecionados, 1):
        cabecalho = f"[{i}/{len(selecionados)}] {c.nome} - {tel_fmt(c.telefone)} (linha {c.linha})"
        if cfg.modo_envio == "api":
            valores = c.variaveis()
            params = ", ".join(f"{{{{{j}}}}}={valores.get(p) or '(VAZIO: vai falhar)'}"
                               for j, p in enumerate(cfg.api_parametros, 1))
            print(f"{cabecalho} - modelo '{cfg.api_template}': {params}")
            continue
        n, texto = montar_mensagem(variacoes, c.variaveis())
        print(f"{cabecalho} - variação {n}")
        print("   " + texto.replace("\n", "\n   ") + "\n")
    return len(selecionados)


def disparar(cfg: config.Config, variacoes: list[str], pendentes: list[Contato],
             cota: int, registro: Registro, resumo: Counter) -> None:
    parada = Parada()
    signal.signal(signal.SIGINT, parada)
    enviados = 0
    falhas_seguidas = 0
    with abrir_canal(cfg) as wa:
        wa.entrar()
        for i, c in enumerate(pendentes, 1):
            if parada.pedida:
                print("Parado pelo usuário.")
                break
            if enviados >= cota:
                print(f"Cota desta execução atingida ({cota} envios).")
                break
            if not dentro_do_horario(cfg, datetime.now(cfg.fuso)):
                print("Fim da janela de horário; encerrando.")
                break

            n, texto = montar_mensagem(variacoes, c.variaveis())
            print(f"[{i}/{len(pendentes)}] {c.nome} - {tel_fmt(c.telefone)} - variação {n}: ", end="", flush=True)
            status, erro = wa.enviar(c.telefone, texto, c.variaveis())
            registro.registrar(c.telefone, c.nome, c.cidade, status, n, erro)
            resumo[status] += 1
            print(status + (f" - {erro}" if erro else ""), flush=True)

            if not wa.ativo:
                print(f"Envio interrompido: {getattr(wa, 'motivo_parada', '') or 'o navegador foi fechado'}.")
                break
            falhas_seguidas = falhas_seguidas + 1 if status == FALHOU else 0
            if falhas_seguidas >= MAX_FALHAS_SEGUIDAS:
                print(f"{MAX_FALHAS_SEGUIDAS} falhas seguidas: parando por segurança "
                      "(pode ser restrição do WhatsApp). Confira o WhatsApp no celular antes de rodar de novo.")
                break
            if status == ENVIADO:
                enviados += 1
            if i == len(pendentes) or enviados >= cota or parada.pedida:
                continue
            if status == ENVIADO and enviados % ENVIOS_ATE_PAUSA_LONGA == 0:
                esperar(random.uniform(*PAUSA_LONGA_S), parada, f"pausa longa após {enviados} envios")
            else:
                esperar(random.uniform(cfg.intervalo_min, cfg.intervalo_max), parada, "intervalo")
        else:
            if enviados < cota:
                print("Todos os contatos da planilha foram processados.")


def _ler_terminal(fila: queue.Queue) -> None:
    """Lê comandos do terminal numa thread separada, para o script poder vigiar o WhatsApp ao mesmo tempo."""
    while True:
        try:
            fila.put(input())
        except (EOFError, OSError):
            fila.put("s")
            return


def assistir(cfg: config.Config, variacoes: list[str], pendentes: list[Contato],
             cota: int, registro: Registro, resumo: Counter) -> None:
    """Modo assistido: o script abre a conversa com a mensagem escrita; você confere e aperta Enter no WhatsApp."""
    from whatsapp import PRONTO, WhatsApp

    comandos: queue.Queue = queue.Queue()
    threading.Thread(target=_ler_terminal, args=(comandos,), daemon=True).start()
    print("MODO ASSISTIDO: a mensagem aparece escrita no WhatsApp. Confira e aperte Enter LÁ para enviar.\n"
          "No terminal (digite e aperte Enter): p = pular este contato | x = nunca enviar para ele | s = sair\n")
    enviados = 0
    ultimo_envio: float | None = None
    with WhatsApp(cfg.perfil_dir) as wa:
        wa.entrar()
        for i, c in enumerate(pendentes, 1):
            if enviados >= cota:
                print(f"\nCota desta execução atingida ({cota} envios).")
                break
            if ultimo_envio is not None:
                resta = cfg.intervalo_min - (time.monotonic() - ultimo_envio)
                if resta > 0:
                    print(f"   aguardando {resta:.0f}s antes do próximo (intervalo mínimo)...", flush=True)
                    time.sleep(resta)

            n, texto = montar_mensagem(variacoes, c.variaveis())
            print(f"\n[{i}/{len(pendentes)}] {c.nome} - {tel_fmt(c.telefone)}", flush=True)
            status, erro = wa.preparar(c.telefone, texto)
            if status != PRONTO:
                registro.registrar(c.telefone, c.nome, c.cidade, status, n, erro)
                resumo[status] += 1
                print(f"   {status}" + (f" - {erro}" if erro else ""))
                if not wa.ativo:
                    print("O navegador foi fechado; encerrando.")
                    break
                continue

            print("   Pronta no WhatsApp: confira e aperte Enter lá. (p = pular | x = nunca enviar | s = sair)",
                  flush=True)
            while not comandos.empty():  # ignora o que foi digitado antes
                comandos.get_nowait()
            acao = None
            while acao is None:
                if not wa.ativo:
                    acao = "fechado"
                    break
                try:
                    cmd = comandos.get(timeout=0.7).strip().lower()
                except queue.Empty:
                    cmd = None
                if cmd in ("p", "x", "s"):
                    acao = cmd
                elif cmd is not None:
                    print("   Use p, x ou s. Para enviar, aperte Enter na janela do WhatsApp.", flush=True)
                elif wa.foi_enviada():
                    acao = "enviado"

            if acao == "enviado":
                registro.registrar(c.telefone, c.nome, c.cidade, ENVIADO, n, "")
                resumo[ENVIADO] += 1
                enviados += 1
                ultimo_envio = time.monotonic()
                print(f"   ENVIADO ({enviados}/{cota})", flush=True)
                continue
            wa.descartar_rascunho()
            if acao == "x":
                registro.registrar(c.telefone, c.nome, c.cidade, DESCARTADO, n, "descartado no modo assistido")
                resumo[DESCARTADO] += 1
                print("   descartado: não vai receber mensagem")
            elif acao == "p":
                print("   pulado: volta numa próxima vez")
            else:
                print("\nEncerrando." if acao == "s" else "\nO navegador foi fechado; encerrando.")
                break
        else:
            print("\nTodos os contatos da planilha foram processados.")


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(description="Dispara mensagens de prospecção pelo WhatsApp Web.")
    parser.add_argument("arquivo", nargs="?",
                        help="planilha de contatos (.csv ou .xlsx); se omitido, usa PLANILHA do .env")
    parser.add_argument("--limite", type=int, help="máximo de envios nesta execução")
    parser.add_argument("--incluir-com-site", action="store_true", help="não pula quem já tem site")
    modo = parser.add_mutually_exclusive_group()
    modo.add_argument("--teste", action="store_true", help="envia uma mensagem só para MEU_NUMERO_TESTE")
    modo.add_argument("--simular", action="store_true", help="não envia nada, só mostra o que faria")
    modo.add_argument("--assistido", action="store_true",
                      help="o script deixa a mensagem escrita no WhatsApp e você aperta Enter para enviar")
    args = parser.parse_args(argv)
    if args.limite is not None and args.limite < 1:
        parser.error("--limite deve ser 1 ou mais")

    cfg = config.carregar()
    arquivo = args.arquivo or cfg.planilha
    if not arquivo:
        parser.error("informe a planilha ou defina PLANILHA no .env")
    print(f"\n=== {datetime.now(cfg.fuso):%d/%m/%Y %H:%M} - planilha: {arquivo} ===")
    try:
        variacoes = carregar_variacoes(cfg.arquivo_mensagens)
        df = ler_planilha(arquivo)
        colunas = detectar_colunas(df.columns)
    except ColunasNaoEncontradas as e:
        print(e)
        return 1
    except (FileNotFoundError, ValueError) as e:
        print(f"Erro: {e}")
        return 1

    print("Colunas detectadas: " + ", ".join(f"{k} = '{v}'" for k, v in colunas.items()))
    contatos, descartados = preparar_contatos(df, colunas, args.incluir_com_site)
    registro = Registro(cfg.arquivo_registro, cfg.fuso)

    if args.teste:
        try:
            return modo_teste(cfg, variacoes, contatos, registro)
        except RuntimeError as e:
            print(f"Erro: {e}")
            return 1

    agora = datetime.now(cfg.fuso)
    if args.assistido and cfg.modo_envio != "navegador":
        print("O modo assistido usa o WhatsApp Web: defina MODO_ENVIO=navegador no .env.")
        return 1
    if not (args.simular or args.assistido) and not dentro_do_horario(cfg, agora):
        print(f"Fora do horário de envio (seg a sex, {config.descrever_janelas(cfg.janelas)}, "
              f"horário de Brasília). Agora: {agora:%d/%m %H:%M}. Nada foi enviado.")
        return 0

    ja_contatados = registro.ja_contatados()
    pendentes = [c for c in contatos if c.telefone not in ja_contatados]
    resumo = Counter(d.status for d in descartados)
    resumo[JA_CONTATADO] = len(contatos) - len(pendentes)

    mostrar_descartados(descartados)
    if not args.simular:
        registrar_descartados(registro, descartados)

    enviados_hoje = registro.enviados_hoje()
    restante_hoje = max(0, cfg.limite_diario - enviados_hoje)
    print(f"\nPlanilha: {len(df)} linhas, {len(contatos)} válidos, "
          f"{resumo[JA_CONTATADO]} já contatados antes, {len(pendentes)} pendentes.")
    print(f"Hoje: {enviados_hoje}/{cfg.limite_diario} enviados (limite diário).")

    def faltam() -> int:
        ja = registro.ja_contatados()
        return sum(1 for c in contatos if c.telefone not in ja)

    if args.simular:
        cota = min(len(pendentes), args.limite or len(pendentes))
        if restante_hoje < cota:
            print(f"Obs.: no envio real, hoje sairiam no máximo {restante_hoje} (limite diário).")
        imprimir_resumo(resumo, faltam(), simulados=simular(cfg, variacoes, pendentes, cota))
        return 0

    if restante_hoje == 0:
        print(f"Limite diário de {cfg.limite_diario} envios já atingido. Volte amanhã.")
        imprimir_resumo(resumo, faltam())
        return 0
    if not pendentes:
        print("Nenhum contato pendente nesta planilha.")
        imprimir_resumo(resumo, faltam())
        return 0

    cota = min(restante_hoje, args.limite or restante_hoje)
    print(f"Vou enviar até {cota} mensagens agora.\n")
    try:
        (assistir if args.assistido else disparar)(cfg, variacoes, pendentes, cota, registro, resumo)
    except KeyboardInterrupt:
        print("\nInterrompido na hora. Confira no WhatsApp se o último contato recebeu a mensagem.")
    except RuntimeError as e:
        print(f"Erro: {e}")
    if registro.enviados_hoje() >= cfg.limite_diario:
        print(f"Limite diário de {cfg.limite_diario} envios atingido.")
    imprimir_resumo(resumo, faltam())
    return 0


if __name__ == "__main__":
    sys.exit(main())
