"""Ferramenta calcular: aritmética e porcentagens avaliadas no servidor, sem eval.

O 9B erra contas de cabeça ("sete vezes oito dá quarenta e oito"). O modelo só
escreve a expressão ("7 * 8", "15% * 200"); quem faz a conta é o servidor, que
percorre a árvore do `ast` aceitando apenas números, + - * / ( ), potência pequena e
%. Nada de nomes, chamadas, atributos ou índices: não há como executar código."""

import ast
import json
import math
import operator
import re

DEFINICAO = {
    "type": "function",
    "function": {
        "name": "calcular",
        "description": (
            "Faz contas: + - * / ( ) e porcentagem. Escreva só números e símbolos, por "
            'exemplo "7 * 8", "100 / 4", "15% * 200" (15 por cento de 200).'
        ),
        "parameters": {
            "type": "object",
            "properties": {"expressao": {"type": "string"}},
            "required": ["expressao"],
        },
    },
}

LIMITE_TEXTO = 120
# O 9B erra ao escrever números por extenso ("Cento dividido por quatro"); com
# algarismos, quem lê por extenso é o pipeline/voz.py, sem erro.
ORIENTACAO = "Diga a conta e o resultado com algarismos, por exemplo: 7 vezes 8 dá 56."
LIMITE_VALOR = 1e15
LIMITE_EXPOENTE = 12

_BINARIOS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}
_UNARIOS = {ast.UAdd: operator.pos, ast.USub: operator.neg}
_PORCENTO = re.compile(r"(\d+(?:\.\d+)?)\s*%")
_SO_CONTA = re.compile(r"[\d\s.+\-*/()%^]*")


class ContaInvalida(ValueError):
    pass


def _preparar(expressao: str) -> str:
    """Troca a escrita comum pela do Python: vírgula decimal, x, ×, ÷, ^ e %."""
    t = expressao.strip().lower()
    if len(t) > LIMITE_TEXTO:
        raise ContaInvalida("expressão longa demais")
    t = re.sub(r"(?<=\d),(?=\d)", ".", t)  # 3,5 → 3.5 (o ponto já é decimal)
    t = t.replace("×", "*").replace("÷", "/").replace("x", "*").replace("^", "**")
    if not _SO_CONTA.fullmatch(t):
        raise ContaInvalida("só números e operadores")
    return _PORCENTO.sub(r"(\1/100)", t)


def _avaliar(no: ast.AST) -> float:
    if isinstance(no, ast.Expression):
        return _avaliar(no.body)
    if isinstance(no, ast.Constant) and type(no.value) in (int, float):
        return no.value
    if isinstance(no, ast.UnaryOp) and type(no.op) in _UNARIOS:
        return _UNARIOS[type(no.op)](_avaliar(no.operand))
    if isinstance(no, ast.BinOp) and type(no.op) in _BINARIOS:
        esquerda, direita = _avaliar(no.left), _avaliar(no.right)
        if isinstance(no.op, ast.Pow) and abs(direita) > LIMITE_EXPOENTE:
            raise ContaInvalida("expoente grande demais")
        try:
            valor = _BINARIOS[type(no.op)](esquerda, direita)
        except ZeroDivisionError:
            raise ContaInvalida("divisão por zero") from None
        if isinstance(valor, complex) or not math.isfinite(valor) or abs(valor) > LIMITE_VALOR:
            raise ContaInvalida("resultado fora do limite")
        return valor
    raise ContaInvalida("só números e operadores")


def avaliar(expressao: str) -> float:
    """O valor da expressão; ContaInvalida se ela não for uma conta simples."""
    try:
        arvore = ast.parse(_preparar(expressao), mode="eval")
    except SyntaxError:
        raise ContaInvalida("expressão malformada") from None
    return _avaliar(arvore)


def formatar(valor: float) -> str:
    """Em português, como se escreve: 56, 3,5, 0,33 (até 4 casas, sem zeros à toa)."""
    if float(valor).is_integer():
        return str(int(valor))
    return f"{round(valor, 4):.4f}".rstrip("0").rstrip(".").replace(".", ",")


def calcular(expressao: str) -> str:
    """O conteúdo da mensagem "tool": JSON com o resultado ou o erro."""
    try:
        resultado = formatar(avaliar(expressao))
    except ContaInvalida as e:
        return json.dumps({"erro": f"não consegui calcular: {e}"}, ensure_ascii=False)
    return json.dumps(
        {
            "expressao": expressao.strip()[:LIMITE_TEXTO],
            "resultado": resultado,
            "orientacao": ORIENTACAO,
        },
        ensure_ascii=False,
    )
