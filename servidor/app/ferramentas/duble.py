"""Dublê das ferramentas externas para a seleção do LLM (experimentos/selecao_llm, E2 §4.1).

Com PEGASUS_DUBLE_FERRAMENTAS=<arquivo.json>, o cliente HTTP das ferramentas (rede.py)
responde com gravações em vez de ir à internet: clima (Open-Meteo), Wikipédia e
busca (SearXNG) devolvem sempre o mesmo para todos os modelos comparados. Um pedido
sem gravação devolve 599 e é contado (falha do dublê, evento de infraestrutura).

Formato do arquivo (gerado por `Gravador`, nunca editado à mão para os experimentos):

    {"gravacoes": [{"metodo": "GET", "url": "https://api.open-meteo.com/v1/forecast",
                    "params": {"latitude": "-16.36", ...}, "status": 200,
                    "corpo": {...}, "atraso_ms": 180}]}

A chave é o método, a URL sem a consulta e os parâmetros ordenados. O `atraso_ms`
reproduz o tempo de rede medido na gravação (0 para medir só o modelo).
"""

import asyncio
import json
from pathlib import Path

import httpx

STATUS_SEM_GRAVACAO = 599


def _chave(metodo: str, url: httpx.URL) -> str:
    base = str(url.copy_with(query=None))
    params = sorted(url.params.multi_items())
    return json.dumps([metodo.upper(), base, params], ensure_ascii=False)


def _chave_gravada(g: dict) -> str:
    url = httpx.URL(g["url"], params=g.get("params") or {})
    return _chave(g.get("metodo", "GET"), url)


class Duble(httpx.AsyncBaseTransport):
    """Transporte que só responde com as gravações."""

    def __init__(self, gravacoes: list[dict], atraso: bool = True):
        self._respostas = {_chave_gravada(g): g for g in gravacoes}
        self._atraso = atraso
        self.sem_gravacao: list[str] = []  # chaves pedidas e não gravadas
        self.atendidos = 0

    @classmethod
    def do_arquivo(cls, caminho: Path, atraso: bool = True) -> "Duble":
        dados = json.loads(Path(caminho).read_text(encoding="utf-8"))
        return cls(dados["gravacoes"], atraso)

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        chave = _chave(request.method, request.url)
        gravada = self._respostas.get(chave)
        if gravada is None:
            self.sem_gravacao.append(chave)
            return httpx.Response(STATUS_SEM_GRAVACAO, json={"erro": "sem gravação"})
        if self._atraso and gravada.get("atraso_ms"):
            await asyncio.sleep(gravada["atraso_ms"] / 1000)
        self.atendidos += 1
        return httpx.Response(gravada.get("status", 200), json=gravada.get("corpo"))


class Gravador(httpx.AsyncBaseTransport):
    """Passa os pedidos ao transporte real e grava cada resposta JSON, com o tempo."""

    def __init__(self, real: httpx.AsyncBaseTransport | None = None):
        self._real = real or httpx.AsyncHTTPTransport()
        self.gravacoes: list[dict] = []

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        inicio = asyncio.get_running_loop().time()
        resposta = await self._real.handle_async_request(request)
        corpo_bruto = await resposta.aread()
        ms = round((asyncio.get_running_loop().time() - inicio) * 1000)
        try:
            corpo = json.loads(corpo_bruto)
        except ValueError:
            corpo = None
        self.gravacoes.append(
            {
                "metodo": request.method,
                "url": str(request.url.copy_with(query=None)),
                "params": dict(request.url.params.multi_items()),
                "status": resposta.status_code,
                "corpo": corpo,
                "atraso_ms": ms,
            }
        )
        return httpx.Response(resposta.status_code, json=corpo)

    def salvar(self, caminho: Path) -> None:
        dados = {"gravacoes": self.gravacoes}
        Path(caminho).write_text(json.dumps(dados, ensure_ascii=False, indent=1), "utf-8")
