import random

import pytest

from mensagens import aplicar_spintax, carregar_variacoes, montar_mensagem, renderizar


def sorteios(modelo, valores=None, n=200):
    return {renderizar(modelo, valores or {}, random.Random(i)) for i in range(n)}


def test_spintax_sorteia_todas_as_opcoes():
    assert sorteios("{Olá|Oi|Bom dia}, tudo bem?") == {"Olá, tudo bem?", "Oi, tudo bem?", "Bom dia, tudo bem?"}


def test_spintax_aninhado():
    assert sorteios("{a|{b|c}}") == {"a", "b", "c"}


def test_chaves_sem_pipe_ficam_intactas():
    assert aplicar_spintax("preço {fixo}", random.Random(1)) == "preço {fixo}"


def test_variaveis_preenchidas():
    valores = {"nome": "Padaria Sol", "cidade": "Fortaleza", "categoria": "padarias"}
    assert renderizar("Oi {{nome}}, de {{ cidade }} ({{categoria}})", valores) == \
        "Oi Padaria Sol, de Fortaleza (padarias)"


@pytest.mark.parametrize("modelo, esperado", [
    ("Olá {{nome}}, tudo bem?", "Olá, tudo bem?"),
    ("Olá {{nome}}!", "Olá!"),
    ("{{nome}} é uma ótima empresa", "é uma ótima empresa"),
    ("Empresas em {{cidade}} crescem", "Empresas em crescem"),
    ("Oi {{nome}} {{cidade}}, tudo?", "Oi, tudo?"),
    ("Fim {{nome}}", "Fim"),
])
def test_variavel_vazia_nao_deixa_espaco(modelo, esperado):
    assert renderizar(modelo, {"nome": "", "cidade": "  "}) == esperado


def test_variavel_dentro_do_spintax_e_valor_com_pipe():
    saidas = sorteios("{Oi {{nome}}|Olá}", {"nome": "Bar | Café"})
    assert saidas == {"Oi Bar | Café", "Olá"}


def test_quebras_de_linha_preservadas():
    assert renderizar("Linha 1 {{nome}}\nLinha 2", {"nome": ""}) == "Linha 1\nLinha 2"


def test_carregar_variacoes(tmp_path):
    arq = tmp_path / "m.txt"
    arq.write_text("Primeira {{nome}}\n---\n\nSegunda\nlinha\n  ---  \nTerceira\n", encoding="utf-8")
    assert carregar_variacoes(arq) == ["Primeira {{nome}}", "Segunda\nlinha", "Terceira"]


def test_variavel_desconhecida_da_erro(tmp_path):
    arq = tmp_path / "m.txt"
    arq.write_text("Oi {{empresa}}", encoding="utf-8")
    with pytest.raises(ValueError, match="empresa"):
        carregar_variacoes(arq)


def test_montar_mensagem_sorteia_variacao():
    variacoes = ["A {{nome}}", "B {{nome}}"]
    resultados = {montar_mensagem(variacoes, {"nome": "X"}, random.Random(i)) for i in range(50)}
    assert resultados == {(1, "A X"), (2, "B X")}
