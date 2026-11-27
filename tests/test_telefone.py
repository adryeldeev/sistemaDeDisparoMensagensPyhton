import pytest

from contatos import normalizar_telefone


@pytest.mark.parametrize("entrada, esperado", [
    ("(85) 99999-8888", "5585999998888"),
    ("+55 85 99999-8888", "5585999998888"),
    ("5585999998888", "5585999998888"),
    ("085 99999-8888", "5585999998888"),
    ("85999998888.0", "5585999998888"),          # célula lida como número
    ("85 9999-8888", "5585999998888"),           # 8 dígitos começando com 9: ganha o 9º
    ("(11) 8888-7777", "5511988887777"),         # 8 dígitos começando com 8
    ("55 85 6666-5555", "5585966665555"),        # com 55 e 8 dígitos
    ("55 99999-8888", "5555999998888"),          # DDD 55 (RS) sem código do país
    ("55 55 99999-8888", "5555999998888"),       # DDD 55 com código do país
    ("(85) 3333-4444 / (85) 99999-8888", "5585999998888"),  # usa o celular
])
def test_celulares_validos(entrada, esperado):
    assert normalizar_telefone(entrada) == (esperado, "")


@pytest.mark.parametrize("entrada", ["(85) 3333-4444", "85 2222-1111", "5585 4444-0000", "11 5555-1234"])
def test_fixo(entrada):
    assert normalizar_telefone(entrada) == (None, "fixo")


@pytest.mark.parametrize("entrada, trecho", [
    ("", "vazio"),
    (None, "vazio"),
    ("nan", "vazio"),
    ("12345", "tamanho"),
    ("+1 415 555 2671", "inválido"),     # 11 dígitos, mas não é celular BR
    ("(20) 99999-8888", "DDD"),
    ("(85) 89999-8888", "inválido"),     # 9 dígitos sem começar com 9
    ("(85) 1234-5678", "inválido"),      # 8 dígitos começando com 1
])
def test_invalidos(entrada, trecho):
    numero, motivo = normalizar_telefone(entrada)
    assert numero is None
    assert trecho in motivo
