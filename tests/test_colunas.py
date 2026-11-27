import pandas as pd
import pytest

from contatos import ColunasNaoEncontradas, detectar_colunas, ler_planilha, preparar_contatos
from registro import INVALIDO, PULADO_DUPLICADO, PULADO_TEM_SITE


def test_colunas_em_portugues_com_acentos_e_maiusculas():
    colunas = ["NOME", "Telefône", "Município", "Categoria", "Site"]
    assert detectar_colunas(colunas) == {
        "nome": "NOME", "telefone": "Telefône", "cidade": "Município",
        "categoria": "Categoria", "site": "Site",
    }


def test_colunas_do_google_maps():
    colunas = ["title", "categoryName", "city", "phone", "phoneUnformatted", "website"]
    assert detectar_colunas(colunas) == {
        "nome": "title", "telefone": "phone", "site": "website",
        "cidade": "city", "categoria": "categoryName",
    }


def test_colunas_por_prefixo():
    achadas = detectar_colunas(["Nome Fantasia", "Celular/WhatsApp"])
    assert achadas == {"nome": "Nome Fantasia", "telefone": "Celular/WhatsApp"}


def test_sem_coluna_obrigatoria_mostra_colunas_encontradas():
    with pytest.raises(ColunasNaoEncontradas) as erro:
        detectar_colunas(["Razão Social", "Fone"])
    assert erro.value.faltando == ["nome", "telefone"]
    assert "Razão Social" in str(erro.value) and "Fone" in str(erro.value)


def _df():
    return pd.DataFrame({
        "nome": ["A", "B", "C", "D", "E"],
        "telefone": ["(85) 99999-1111", "(85) 3333-4444", "85999991111", "(85) 98888-2222", "11 97777-3333"],
        "site": ["", "", "", "www.d.com.br", "-"],
    })


def test_preparar_contatos_filtra():
    df = _df()
    validos, descartados = preparar_contatos(df, detectar_colunas(df.columns))
    assert [c.nome for c in validos] == ["A", "E"]
    assert [(d.contato.nome, d.status) for d in descartados] == [
        ("B", INVALIDO), ("C", PULADO_DUPLICADO), ("D", PULADO_TEM_SITE),
    ]
    assert descartados[1].motivo == "repetido na planilha (linha 2)"


def test_incluir_com_site():
    df = _df()
    validos, _ = preparar_contatos(df, detectar_colunas(df.columns), incluir_com_site=True)
    assert [c.nome for c in validos] == ["A", "D", "E"]


def test_ler_csv_com_ponto_e_virgula_e_latin1(tmp_path):
    arq = tmp_path / "c.csv"
    arq.write_text("Empresa;Telefone;Cidade\nPadaria São João;85999991111;Fortaleza\n", encoding="latin-1")
    df = ler_planilha(arq)
    assert list(df.columns) == ["Empresa", "Telefone", "Cidade"]
    assert df.iloc[0]["Empresa"] == "Padaria São João"
    assert df.iloc[0]["Telefone"] == "85999991111"


def test_ler_xlsx_com_telefone_numerico(tmp_path):
    arq = tmp_path / "c.xlsx"
    pd.DataFrame({"name": ["X"], "phone": [85999991111]}).to_excel(arq, index=False)
    df = ler_planilha(arq)
    validos, _ = preparar_contatos(df, detectar_colunas(df.columns))
    assert validos[0].telefone == "5585999991111"
