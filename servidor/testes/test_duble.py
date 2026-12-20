"""Dublê das ferramentas externas e extensão do teste de carga (seleção do LLM)."""

import asyncio
import json
import random

import httpx
import pytest

from app.ferramentas import duble, rede
from scripts import carga

PREVISAO = "https://api.open-meteo.com/v1/forecast"


def _gravacao(params, corpo, status=200, atraso_ms=0):
    return {"metodo": "GET", "url": PREVISAO, "params": params, "status": status,
            "corpo": corpo, "atraso_ms": atraso_ms}  # fmt: skip


def test_duble_responde_com_a_gravacao_independente_da_ordem_dos_parametros():
    d = duble.Duble([_gravacao({"latitude": "-16.36", "longitude": "-49.5"}, {"t": 31})])

    async def pedir():
        async with httpx.AsyncClient(transport=d) as c:
            r = await c.get(PREVISAO, params={"longitude": "-49.5", "latitude": "-16.36"})
            return r.status_code, r.json()

    assert asyncio.run(pedir()) == (200, {"t": 31})
    assert d.atendidos == 1 and not d.sem_gravacao


def test_pedido_sem_gravacao_e_contado_e_devolve_599():
    d = duble.Duble([])

    async def pedir():
        async with httpx.AsyncClient(transport=d) as c:
            return (await c.get(PREVISAO, params={"latitude": "1"})).status_code

    assert asyncio.run(pedir()) == duble.STATUS_SEM_GRAVACAO
    assert len(d.sem_gravacao) == 1


def test_gravador_grava_o_que_o_real_respondeu_e_o_duble_reproduz(tmp_path):
    def real(request):
        return httpx.Response(200, json={"eco": request.url.params["q"]})

    gravador = duble.Gravador(httpx.MockTransport(real))

    async def gravar():
        async with httpx.AsyncClient(transport=gravador) as c:
            return (await c.get("http://127.0.0.1:8104/search", params={"q": "placar"})).json()

    assert asyncio.run(gravar()) == {"eco": "placar"}
    arquivo = tmp_path / "gravacoes.json"
    gravador.salvar(arquivo)
    d = duble.Duble.do_arquivo(arquivo, atraso=False)

    async def reproduzir():
        async with httpx.AsyncClient(transport=d) as c:
            return (await c.get("http://127.0.0.1:8104/search", params={"q": "placar"})).json()

    assert asyncio.run(reproduzir()) == {"eco": "placar"}


def test_rede_usa_o_duble_com_a_variavel(monkeypatch, tmp_path):
    arquivo = tmp_path / "g.json"
    arquivo.write_text(json.dumps({"gravacoes": [_gravacao({"a": "1"}, {"ok": True})]}))
    monkeypatch.setenv("PEGASUS_DUBLE_FERRAMENTAS", str(arquivo))
    rede.usar_transporte(None)
    try:
        assert asyncio.run(rede.obter_json(PREVISAO, {"a": "1"})) == {"ok": True}
    finally:
        rede.usar_transporte(None)


def test_sem_a_variavel_a_rede_nao_usa_duble(monkeypatch):
    monkeypatch.delenv("PEGASUS_DUBLE_FERRAMENTAS", raising=False)
    rede.usar_transporte(None)
    assert not isinstance(rede._transporte, duble.Duble)
    rede.usar_transporte(None)


def test_pausa_padrao_e_uniforme_e_a_exponencial_tem_a_media_pedida():
    sorteio = random.Random(1)
    assert all(1 <= carga.pausa_entre_falas(sorteio, None) <= 4 for _ in range(100))
    pausas = [carga.pausa_entre_falas(sorteio, 8.0) for _ in range(20_000)]
    assert sum(pausas) / len(pausas) == pytest.approx(8.0, rel=0.05)
