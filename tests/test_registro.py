from datetime import date

from config import FUSO
from registro import ENVIADO, FALHOU, MAX_FALHAS, NOME_TESTE, SEM_WHATSAPP, Registro


def test_ja_contatados(tmp_path):
    r = Registro(tmp_path / "enviados.csv", FUSO)
    r.registrar("1", "A", "", ENVIADO)
    r.registrar("2", "B", "", SEM_WHATSAPP)
    r.registrar("3", "C", "", FALHOU)                 # 1 falha: tenta de novo
    for _ in range(MAX_FALHAS):
        r.registrar("4", "D", "", FALHOU)             # falhas demais: desiste
    r.registrar("5", NOME_TESTE, "", ENVIADO)         # teste não bloqueia
    assert r.ja_contatados() == {"1", "2", "4"}


def test_enviados_hoje_e_releitura(tmp_path):
    caminho = tmp_path / "enviados.csv"
    r = Registro(caminho, FUSO)
    r.registrar("1", "A", "Cidade, com vírgula", ENVIADO, 1, "erro\ncom quebra")
    r.registrar("2", NOME_TESTE, "", ENVIADO)
    r.registrar("3", "C", "", FALHOU)
    relido = Registro(caminho, FUSO)
    assert relido.linhas[0]["cidade"] == "Cidade, com vírgula"
    assert relido.linhas[0]["erro"] == "erro com quebra"
    hoje = relido.linhas[0]["data_hora"][:10]
    assert relido.enviados_hoje(date.fromisoformat(hoje)) == 1
    assert relido.enviados_hoje(date(2000, 1, 1)) == 0
