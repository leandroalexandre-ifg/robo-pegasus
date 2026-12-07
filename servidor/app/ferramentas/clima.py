"""Ferramenta clima: tempo atual e previsão de 3 dias, do Open-Meteo (sem chave).

Os dados do Open-Meteo são CC BY 4.0 (atribuição em docs/licencas.md)."""

import json
import math
import re
from datetime import date

from app.ferramentas.atualidade import _normalizar
from app.ferramentas.rede import Cache, Resultado, obter_json

GEOCODIFICACAO = "https://geocoding-api.open-meteo.com/v1/search"
PREVISAO = "https://api.open-meteo.com/v1/forecast"
# Nome interno da fonte (registro e Consulta.fonte); o robô não cita fontes em voz.
# A atribuição do Open-Meteo (CC BY 4.0) fica em docs/licencas.md.
FONTE = "open-meteo"  # nome interno, só para o registro: o robô não cita fontes

DEFINICAO = {
    "type": "function",
    "function": {
        "name": "clima",
        "description": "Tempo agora e previsão de 3 dias. Sem cidade: a do robô.",
        "parameters": {"type": "object", "properties": {"cidade": {"type": "string"}}},
    },
}

# Códigos WMO do Open-Meteo.
_TEMPO = {
    0: "céu limpo",
    1: "poucas nuvens",
    2: "parcialmente nublado",
    3: "nublado",
    45: "neblina",
    48: "neblina com geada",
    51: "garoa fraca",
    53: "garoa",
    55: "garoa forte",
    56: "garoa congelante",
    57: "garoa congelante forte",
    61: "chuva fraca",
    63: "chuva",
    65: "chuva forte",
    66: "chuva congelante",
    67: "chuva congelante forte",
    71: "neve fraca",
    73: "neve",
    75: "neve forte",
    77: "grãos de neve",
    80: "pancadas de chuva fracas",
    81: "pancadas de chuva",
    82: "pancadas de chuva fortes",
    85: "pancadas de neve",
    86: "pancadas de neve fortes",
    95: "trovoadas",
    96: "trovoadas com granizo",
    99: "trovoadas com granizo forte",
}
_DIAS = ("hoje", "amanhã", "depois de amanhã")

_lugares = Cache(validade_s=math.inf, maximo=256)  # cidade → lugar: não muda
_previsoes = Cache(validade_s=600)  # lugar → previsão: 10 min


def _graus(v: float | None) -> str | None:
    return None if v is None else f"{round(v)} graus"


def _pct(v: float | None) -> str | None:
    return None if v is None else f"{round(v)} por cento"


def _sem_vazios(d: dict) -> dict:
    return {k: v for k, v in d.items() if v is not None}


async def _lugar(cidade: str) -> dict | None:
    chave = cidade.casefold()
    if (lugar := _lugares.obter(chave)) is not None:
        return lugar or None
    dados = await obter_json(
        GEOCODIFICACAO, {"name": cidade, "count": 5, "language": "pt", "format": "json"}
    )
    candidatos = (dados.get("results") if isinstance(dados, dict) else None) or []
    # Primeiro os de nome igual ao pedido ("Salvador" não é "El Salvador", mais populoso);
    # entre eles, o mais populoso (há várias "Santa Maria").
    pedido = _normalizar(cidade)
    melhor = max(
        candidatos,
        key=lambda r: (_normalizar(str(r.get("name") or "")) == pedido, r.get("population") or 0),
        default=None,
    )
    lugar = {}
    if melhor and "latitude" in melhor and "longitude" in melhor:
        nome = ", ".join(
            dict.fromkeys(
                p for p in (melhor.get("name"), melhor.get("admin1"), melhor.get("country")) if p
            )
        )
        lugar = {"nome": nome, "lat": melhor["latitude"], "lon": melhor["longitude"]}
    _lugares.guardar(chave, lugar)
    return lugar or None


async def _previsao(lugar: dict) -> dict:
    chave = (lugar["lat"], lugar["lon"])
    if (previsao := _previsoes.obter(chave)) is not None:
        return previsao
    previsao = await obter_json(
        PREVISAO,
        {
            "latitude": lugar["lat"],
            "longitude": lugar["lon"],
            "current": "temperature_2m,apparent_temperature,relative_humidity_2m,"
            "weather_code,wind_speed_10m",
            "daily": "weather_code,temperature_2m_max,temperature_2m_min,"
            "precipitation_probability_max",
            "timezone": "auto",
            # 7 dias: "vai chover no sábado?", "e no fim de semana?". O LLM só vê 3.
            "forecast_days": 7,
        },
    )
    _previsoes.guardar(chave, previsao)
    return previsao


def _resumo(lugar: dict, p: dict) -> dict:
    atual = p.get("current") or {}
    diario = p.get("daily") or {}
    dias = []
    for i, nome in enumerate(_DIAS):

        def valor(campo, i=i):
            lista = diario.get(campo) or []
            return lista[i] if i < len(lista) else None

        if valor("weather_code") is None and valor("temperature_2m_max") is None:
            continue
        dias.append(
            _sem_vazios(
                {
                    "dia": nome,
                    "tempo": _TEMPO.get(valor("weather_code")),
                    "minima": _graus(valor("temperature_2m_min")),
                    "maxima": _graus(valor("temperature_2m_max")),
                    "chance_de_chuva": _pct(valor("precipitation_probability_max")),
                }
            )
        )
    agora = _sem_vazios(
        {
            "temperatura": _graus(atual.get("temperature_2m")),
            "sensacao": _graus(atual.get("apparent_temperature")),
            "tempo": _TEMPO.get(atual.get("weather_code")),
            "umidade": _pct(atual.get("relative_humidity_2m")),
            "vento": None
            if atual.get("wind_speed_10m") is None
            else f"{round(atual['wind_speed_10m'])} quilômetros por hora",
        }
    )
    return _sem_vazios({"cidade": lugar["nome"], "agora": agora or None, "previsao": dias or None})


async def clima(cidade: str | None, cidade_padrao: str) -> Resultado:
    cidade = (cidade or "").strip()[:80] or cidade_padrao
    lugar = await _lugar(cidade)
    if lugar is None:
        return Resultado(f"Cidade não encontrada: {cidade}.")
    previsao = await _previsao(lugar)
    texto = json.dumps(_resumo(lugar, previsao), ensure_ascii=False, separators=(",", ":"))
    dados = {"cidade": lugar["nome"].split(",")[0], "previsao": previsao}
    return Resultado(texto, FONTE, dados)


# A fala da resposta, montada aqui a partir dos números do Open-Meteo: o 9B trocava e
# contradizia os números ("não fará calor… até 31 graus"). Os números saem em
# algarismos e o pipeline/voz.py os lê por extenso.

_SEMANA = ("segunda", "terca", "quarta", "quinta", "sexta", "sabado", "domingo")
_SEMANA_DITA = ("na segunda", "na terça", "na quarta", "na quinta", "na sexta", "no sábado")
_SEMANA_DITA += ("no domingo",)
_CODIGOS_DE_CHUVA = frozenset({*range(51, 68), *range(80, 83), 95, 96, 99})
_ASPECTOS = (
    ("chuva", re.compile(r"\b(chov\w*|chuv\w*|guarda[- ]?chuva|molhar)")),
    ("frio", re.compile(r"\b(frio|casaco|agasalho|blusa|esfriar)\b")),
    ("calor", re.compile(r"\b(calor|quente|esquentar)\b")),
    ("temperatura", re.compile(r"\b(temperatura|graus)\b")),
)


def _dias_pedidos(t: str, datas: list[date]) -> list[int] | None:
    """Índices dos dias de que a fala pergunta; None é "agora" (tempo atual e hoje)."""
    if "depois de amanha" in t:
        return [2] if len(datas) > 2 else None
    if "amanha" in t:
        return [1] if len(datas) > 1 else None
    if re.search(r"\b(fim|final) de semana\b", t):
        dias = [i for i, d in enumerate(datas) if d.weekday() >= 5]
        return dias[:2] or None
    for numero, nome in enumerate(_SEMANA):
        if re.search(rf"\b{nome}(-feira)?\b", t):
            return [i for i, d in enumerate(datas) if d.weekday() == numero][:1] or None
    if "hoje" in t:
        return [0]
    return None


def _rotulo(i: int, d: date) -> str:
    return ("hoje", "amanhã", "depois de amanhã")[i] if i < 3 else _SEMANA_DITA[d.weekday()]


def _n(v: float) -> int:
    return round(v)


def _dia(diario: dict, i: int) -> dict:
    def valor(campo):
        lista = diario.get(campo) or []
        return lista[i] if i < len(lista) else None

    return {
        "codigo": valor("weather_code"),
        "maxima": valor("temperature_2m_max"),
        "minima": valor("temperature_2m_min"),
        "chuva": valor("precipitation_probability_max"),
    }


def _sobre_o_dia(aspecto: str, d: dict) -> str | None:
    """O que dizer do dia, sem o rótulo nem a cidade: "deve chover: a chance…"."""
    tempo = _TEMPO.get(d["codigo"])
    maxima, minima, chance = d["maxima"], d["minima"], d["chuva"]
    faixa = None
    if maxima is not None and minima is not None:
        faixa = f"entre {_n(minima)} e {_n(maxima)} graus"
    if aspecto == "chuva":
        if chance is None:
            if d["codigo"] is None:
                return None
            chove = d["codigo"] in _CODIGOS_DE_CHUVA
            return f"{'deve' if chove else 'não deve'} chover, com {tempo}"
        veredito = "deve" if chance >= 60 else "pode" if chance >= 30 else "não deve"
        texto = f"{veredito} chover: a chance de chuva é de {_n(chance)}%"
        if d["codigo"] in _CODIGOS_DE_CHUVA and veredito != "não deve" and tempo != "chuva":
            texto += f", com {tempo}"
        return texto
    if faixa is None:
        return None
    com_faixa = f"com temperatura {faixa}"
    if aspecto == "frio":
        if maxima <= 20 or minima <= 12:
            return f"vai fazer frio, {com_faixa}"
        if minima <= 16:
            return f"vai fazer um pouco de frio, {com_faixa}"
        return f"não vai fazer frio, {com_faixa}"
    if aspecto == "calor":
        if maxima >= 30:
            return f"vai fazer calor, {com_faixa}"
        if maxima >= 26:
            return f"vai fazer um pouco de calor, {com_faixa}"
        return f"não vai fazer calor, {com_faixa}"
    if aspecto == "temperatura":
        return f"a temperatura fica {faixa}"
    partes = [p for p in (tempo, faixa) if p]
    if chance is not None:
        partes.append(f"com {_n(chance)}% de chance de chuva")
    return ": " + ", ".join(partes)  # "no sábado: chuva, entre 19 e 26 graus, …"


def _junto(sobre: str) -> str:
    return sobre if sobre.startswith(":") else f" {sobre}"


def _agora(aspecto: str, p: dict, hoje: dict) -> str | None:
    atual = p.get("current") or {}
    temperatura = atual.get("temperature_2m")
    if temperatura is None:
        return None
    texto = f"agora faz {_n(temperatura)} graus"
    if aspecto == "geral" and (tempo := _TEMPO.get(atual.get("weather_code"))):
        texto += (
            f", com {tempo}" if atual.get("weather_code") in _CODIGOS_DE_CHUVA else f", {tempo}"
        )
    if (resto := _sobre_o_dia(aspecto, hoje)) is not None:
        texto += f"; hoje{_junto(resto)}"
    return texto


def fala(dados: object, pergunta: str) -> str | None:
    """A resposta dita pelo robô, direto ao fato, sem citar a fonte: "Amanhã em Goiânia
    deve chover: a chance de chuva é de 97%, com trovoadas." None se os dados não
    bastam (aí o LLM responde com o JSON, como antes)."""
    if not isinstance(dados, dict) or not isinstance(dados.get("previsao"), dict):
        return None
    t = _normalizar(pergunta)
    aspecto = next((nome for nome, padrao in _ASPECTOS if padrao.search(t)), "geral")
    previsao = dados["previsao"]
    diario = previsao.get("daily") or {}
    try:
        datas = [date.fromisoformat(d) for d in diario.get("time") or []]
    except (TypeError, ValueError):
        datas = []
    em = f" em {dados['cidade']}" if dados.get("cidade") else ""
    dias = _dias_pedidos(t, datas)
    if dias is None:
        if aspecto == "chuva" and datas:
            dias = [0]
        else:
            if (agora := _agora(aspecto, previsao, _dia(diario, 0))) is None:
                return None
            return f"Agora{em} {agora.removeprefix('agora ')}."
    frases = []
    for n, i in enumerate(dias):
        if (sobre := _sobre_o_dia(aspecto, _dia(diario, i))) is None:
            return None
        rotulo = _rotulo(i, datas[i])
        if n == 0:  # "Amanhã em Goiânia vai fazer calor"
            rotulo = f"{rotulo[0].upper()}{rotulo[1:]}{em}"
        frases.append(f"{rotulo}{_junto(sobre)}")
    primeira, *outras = frases
    texto = f"{primeira}."
    for frase in outras:
        texto += f" E {frase}."
    return texto


def limpar_cache() -> None:
    _lugares.limpar()
    _previsoes.limpar()
