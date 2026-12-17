# Robô Pegasus

Repositório: https://github.com/leandroalexandre-ifg/robo-pegasus (branch principal: `main`). Pasta local: `Robo-Pegasus`.

Robô conversacional inspirado no Xiaozhi ESP32: um app Flutter num tablet Android mostra um rosto animado (olhos e boca) e conversa por voz em português. Toda a IA roda num servidor próprio com uma RTX 5090 (32 GB). O robô não tem movimento, motores nem sensores externos.

## Idioma e convenções

- Responda e escreva commits, comentários e documentação em **português do Brasil**.
- Nomes de variáveis, funções e classes podem ficar em inglês. Mensagens exibidas ao usuário ficam sempre em português.
- Use código aberto sempre que possível. Antes de adicionar um modelo, voz ou biblioteca, confira a licença e registre em `docs/licencas.md`.
- Commits pequenos e descritivos, um assunto por commit.

## Ambiente de desenvolvimento

- **Estação de trabalho:** MacBook. O app Flutter é desenvolvido e testado aqui, com o tablet ligado ao Mac.
- **Servidor de IA:** servidor do núcleo NumbERS, no datacenter do IFG, com a RTX 5090. O código de `servidor/` roda e é testado lá, acessado por SSH.
- **Fluxo:** o código vai do Mac para o servidor pelo GitHub (`git push` no Mac, `git pull` no servidor). Nunca edite direto no servidor sem commitar.
- **GPU compartilhada:** o servidor atende outros projetos. Antes de subir o vLLM, confira o uso com `nvidia-smi` e nunca mexa em driver, CUDA ou configurações globais do sistema.
- **Durante o desenvolvimento, o tablet acessa o servidor por um túnel SSH aberto no Mac:**

```bash
ssh -N -L 0.0.0.0:8100:localhost:8100 USUARIO@SERVIDOR_NUMBERS
```

  O tablet, na mesma rede Wi-Fi do Mac, conecta em `ws://IP_DO_MAC:8100/ws`.
- **Acesso publicado:** o Pegasus está em `wss://…/pegasus/ws`, pelo Caddy do SciTech Ear (`tls internal`; rota adicionada no commit `7115a75` do repositório do SciTech Ear), que encaminha para a API (porta 8100). O app confia na CA interna do Caddy (asset embutido). A configuração do Caddy pertence ao SciTech Ear: não alterar daqui.

## Implantação no servidor (Fase 0 concluída)

- Código em `/data/projects/leandro/robo-pegasus`, ambiente em `.venv` (criado com `uv`, **sem pip**: instale pacotes com `~/.local/bin/uv pip install --python .venv ...`).
- Modelos em `modelos/` (`HF_HOME`). Configuração em `~/.config/robo-pegasus/pegasus.env` (modo 600; nunca imprimir).
- Modelo em uso (desde 2026-12-02): `RedHatAI/Qwen3.5-9B-FP8-dynamic`, a 0,45 da GPU (~14,7 GB; com o Whisper, ~17,3 GB), com visão ligada desde 2026-12-16 (até 4 imagens de 512×512 por pedido). O `cyankiwi/Qwen3.8-27B-AWQ-INT4` (0,85, ~26 GB) continua pronto: `pegasus-modelo 27b`. Os dois são multimodais e híbridos (Gated DeltaNet); perfis e medições em `servidor/llm/*.env`.
- vLLM 0.33 + torch 2.14 (CUDA 13.0) na **RTX 5090**, com `--max-model-len 8192 --max-num-seqs 8`. Sem o `--max-num-seqs 8`, o perfil de CUDA graphs pede 13 GB extras e dá falta de memória.
- **GPU0 com defeito** ("Unknown Error" no NVML desde 2026-11; é com o administrador). Por isso: `CUDA_VISIBLE_DEVICES` e `PEGASUS_WHISPER_GPU` no `pegasus.env` são o **UUID** da 5090 (o índice 1 do CUDA não existe mais); o vLLM sobe por `servidor/scripts/vllm_serve.py`, que desliga só o aviso que listava todas as GPUs; e `nvidia-smi -i UUID` falha, então os scripts acham a 5090 na listagem completa.
- Cache de prefixo: o serviço usa `--prefix-match-unit 16`. Com o modelo híbrido, o bloco de cache é de 832 tokens e o estado das camadas Gated DeltaNet só é guardado no fim de cada pedido; por isso a API (`app/aquecimento.py`) manda a cada 60 s um pedido só com o trecho fixo do prompt. Sem isso, a taxa de acerto era 0% e o 1º token levava ~220 ms em vez de ~50 ms.
- Ferramentas (emoção): o serviço também usa `--enable-auto-tool-choice --tool-call-parser qwen3_coder`, porque o template do Qwen3.8 emite chamadas em XML (`<function=...>`). Sem isso o vLLM recusa requisições com `tools`.
- O SciTech Ear também usa a **5090**: `scitechear-api` e `scitechear-worker` (~1,4 GB, fixos) e o Ollama, que carrega um Qwen3 14B sob demanda (13,9 GB). O Pegasus (9B) deixa ~15 GB livres para ele; o 27B não cabe junto. Não usar a GPU0 e não mexer nesses processos.
- Serviços `pegasus-llm.service` (vLLM), `pegasus-api.service` (API) e `pegasus-busca.service` (SearXNG em Docker), no systemd --user, sem `[Install]` (não iniciam com o sistema; limite de 3 tentativas em 10 min). Cópias em `servidor/systemd/`. Ligar/desligar todos juntos: `pegasus-ligar` e `pegasus-desligar` (`servidor/scripts/`, com link em `~/.local/bin`). Estado: `pegasus-status`.
- O `pegasus.env` define `CUDA_HOME` e `PATH` apontando para o `nvcc` do venv e `VLLM_USE_FLASHINFER_SAMPLER=0`: a compilação JIT do FlashInfer falha (nvcc 13.5 com cabeçalhos 13.0), então o amostrador do FlashInfer fica desligado.
- O Qwen3 responde com `<think>` por padrão. Para o robô, desligue o modo de raciocínio na chamada (`"chat_template_kwargs": {"enable_thinking": false}`), por latência.
- Não tocar no SciTech Ear (unidades `scitechear-*`, checkout, Caddy em uso, Ollama, `.env`). Sem sudo.
- Nunca ler `/proc/PID/environ` de nenhum processo, nem dos do Pegasus. Para confirmar a configuração em uso, use os logs (`journalctl --user -u pegasus-api`) ou um endpoint de status.

## Estrutura do repositório

```
servidor/                 Python: servidor de IA
  app/
    main.py               FastAPI + endpoint WebSocket
    pipeline/             vad.py, stt.py, llm.py, tts.py
    sessao.py             estado e histórico de cada robô
    persona/              prompt de sistema e personalidade
  docker/                 Dockerfile e docker-compose (vLLM + servidor)
  testes/
app/                      Flutter: app do tablet
  lib/
    main.dart
    conexao/              cliente WebSocket e protocolo
    audio/                captura, reprodução e cálculo de volume (RMS)
    rosto/                animação e máquina de estados
    config/               endereço do servidor e token
  assets/rive/
docs/
  protocolo.md            especificação das mensagens (fonte da verdade)
  plano.md                roteiro em fases
  licencas.md
```

## Arquitetura

```
Tablet (Flutter)  ──WebSocket wss──►  Servidor (RTX 5090)
  microfone  ── áudio PCM 16 kHz ──►  Silero VAD → faster-whisper → LLM (vLLM) → Piper TTS
  rosto      ◄── estado e emoção ───  LLM
  alto-falante ◄── áudio da resposta ─ Piper TTS
```

- O tablet só capta áudio, toca áudio e anima o rosto. Nenhuma lógica de IA roda no tablet.
- O servidor mantém uma sessão por robô e deve suportar vários tablets ao mesmo tempo.
- A resposta é transmitida em fluxo: o LLM gera texto, o servidor corta em frases e sintetiza a voz frase por frase.

## Servidor (`servidor/`)

| Função | Escolha |
| --- | --- |
| Detecção de fala | Silero VAD |
| Fala → texto | faster-whisper large-v3 em int8_float16 (desde 2026-12-17; antes large-v3-turbo) |
| LLM | Qwen3.8 27B quantizado em 4 bits, servido pelo vLLM (API compatível com OpenAI) |
| LLM alternativo (mais rápido) | Qwen 3.6 35B-A3B |
| Texto → fala | Piper, voz pt-BR |
| Orquestração | Python 3.12, FastAPI, asyncio |

**RTX 5090 (Blackwell):** a configuração que funciona está em "Implantação no servidor". O vLLM ocupa ~26 GB da GPU1 e sobram ~6 GB; decidir na Fase 1 se o Whisper fica nessa folga ou em outro lugar.

Comandos (ajustar quando o projeto existir):

```bash
cd servidor
uv sync                                  # instala dependências
docker compose -f docker/docker-compose.yml up vllm   # sobe o LLM
uv run uvicorn app.main:app --host 0.0.0.0 --port 8000
uv run pytest
uv run ruff check . && uv run ruff format .
```

Regras do servidor:

- Tudo assíncrono. Nunca bloqueie o loop de eventos: rode Whisper e Piper em executor ou processo separado.
- O LLM é chamado pela API compatível com OpenAI do vLLM; não acople o código a um modelo específico. O nome do modelo vem de configuração.
- Configuração por variáveis de ambiente (`.env`, nunca commitado). Tokens dos tablets também.
- Registre o tempo de cada etapa (VAD, STT, primeira frase do LLM, primeira voz) em todo turno de conversa.

## Ferramentas de internet do LLM

- `PEGASUS_FERRAMENTAS=data_hora,clima,wikipedia,busca_web,calcular` (vazio desliga). Código em `servidor/app/ferramentas/`.
- **Regras do servidor** (`pipeline/regras.py`, valem antes do LLM; tudo o que é fixo, sensível ou factual vem do servidor, o LLM só conversa livre; toda resposta tem no máximo 2 frases, cortadas pelo servidor). Ordem: acessibilidade ("repete", "fala mais devagar", só hesitação) > crise > abuso > palavrão > feriado > tema proibido > corpo e saúde > emocional > identidade/menu/privacidade > piada/pedido de curiosidade > cursos (continuação do resumo) > resumo do câmpus > transparência > câmpus > conta > clima > livre.
  - **Segurança** (`persona/bloqueio.toml`/`.py`): palavrão (e xingamento dirigido; "Droga!" e "o burro" não contam) → "Vamos conversar com educação? Assim eu consigo te ajudar."; tema proibido (política inteira, inclusive cargos; nomes de políticos só no filtro de saída, porque a transcrição erra ("IFG Dilma's"); religião e mitologia; adulto; violência, guerras, escravidão, crimes, armas) → "Desse assunto eu não falo. Posso te contar sobre o câmpus, os cursos ou os gastos."; corpo e saúde → "…a um adulto de confiança ou a um professor."; relato de abuso → frase fixa com CAE e Disque 100, rosto triste; crise → frase fixa com o 188. Feriado religioso (Natal, Páscoa, Sexta-feira Santa, Corpus Christi, Nossa Senhora Aparecida, Finados; `religioso = true` em `persona/feriados.toml`): a pergunta de data ("quando é", "que dia é", "é feriado?") tem só a data; qualquer outra fala com o nome vai para a frase de tema (só na entrada; a cidade de Natal não conta). Cumprimento de feriado ("Feliz Natal", "Boa Páscoa", "Feliz Ano Novo", com ou sem "Pegasus") → "Feliz Natal para você também!" etc., rosto feliz, sem o LLM. Nada disso entra na memória; o registro guarda só a intenção.
  - **Filtro de saída:** cada frase do LLM passa por `bloqueio.saida` antes da voz (custo medido em `filtro_saida`); com termo da lista, a resposta inteira vira a frase de tema (na fala emocional, uma frase de acolhimento). Resultado da busca ou da Wikipédia com tema proibido, crime ou acidente bloqueia a resposta (`bloqueio.dados`). Respostas fixas do servidor não passam pelo filtro.
  - **Identidade** (`persona/identidade.toml`): criadores, "quem é você", nome ("Pégaso, o cavalo com asas"), menu e privacidade, sem o LLM.
  - **Piadas** (`persona/piadas.toml`, 100): só as com `revisado = true`; não se repetem na conexão. Revisão: `python -m scripts.revisar piadas|fatos`.
  - **Sem curiosidades** (desde 2026-12-16): pedido de curiosidade ("me conta uma curiosidade", "sabia que…?"; intenção `sugestao`) → "Posso te contar sobre o câmpus, os cursos ou os gastos.", rosto feliz, sem o LLM; o menu não oferece mais curiosidades.
  - **Acessibilidade:** "repete"/"o quê?" repete a última resposta; "fala mais devagar" usa o `length_scale` do Piper (vezes `PEGASUS_TTS_LENTO`) até a despedida; fala só com hesitação ou transcrição com confiança baixa (`avg_logprob` < `PEGASUS_STT_CONFIANCA_MIN`) → "Não entendi direito. Pode repetir?".
  - Conta obriga `calcular` (avaliada com `ast`, sem `eval`; a fala "7 vezes 8 dá 56." é montada no servidor); clima obriga `clima` (cidade só se dita na conversa; "e amanhã?" continua o clima); fala emocional vai sem ferramentas, com pedido de acolher e rosto triste. Detalhes e medições em `docs/ferramentas.md`.
- `data_hora` não é ferramenta: a fala atual vai ao LLM com `[agora: …]` na frente (fuso `PEGASUS_FUSO`), sem rodada extra.
- A consulta enviada ao SearXNG perde "hoje" e "agora"; "atual" fica (melhora a busca de cargos).
- Cargos: **desligados** desde 2026-12-07 (política é tema proibido). O `ferramentas/wikidata.py` continua no código, sem uso.
- O dicionário `persona/pronuncias.toml` corrige as grafias também na transcrição do Whisper (`stt.transcrever`): o "Guiânia" vinha de lá. `[inicio_da_fala]` só vale na transcrição e no começo da fala ("que a gente criou" → "quem te criou"). O `initial_prompt` do Whisper (`WHISPER_PROMPT` em `config.py`) leva o vocabulário do câmpus.
- `clima` (Open-Meteo, cidade padrão `PEGASUS_CIDADE=Inhumas`), `wikipedia` (pt.wikipedia) e `busca_web` (SearXNG local) são oferecidas na requisição da fala. Ao chamar uma, o robô diz "Deixa eu ver…" (já sintetizada), consulta com limite (clima 2,5 s, wikipedia 2 s, busca 3 s; 4 s no total) e responde numa segunda requisição **sem ferramentas**.
- **O robô não cita fontes** (desde 2026-12-02): a resposta vai direto ao fato ("O prefeito de Goiânia é …", "Amanhã em Goiânia vai fazer calor…"). As falas montadas no servidor (clima, consenso, contas) não têm fonte, o prompt pede o fato direto, os DADOS EXTERNOS não trazem o nome da fonte e `emocao.limpar_para_voz` (`sem_citacao`) tira "Segundo a Wikipédia,", "de acordo com uma busca…" e similares se o LLM escrever. Ficam o "Deixa eu ver…" e o aviso de informações divergentes.
- Busca obrigatória: se a fala tem termo de tempo ou atualidade (`ferramentas/atualidade.py`: atual, placar, resultado, preço, notícia; e último, hoje, agora, "quem é o/a" fora de conversa pessoal), a requisição vai com `tool_choice` nomeado para a `busca_web`. Hora, data, clima e contas ficam de fora.
- Divergência: depois da busca, em paralelo com a resposta, o LLM extrai em JSON restrito a resposta curta de cada resultado, e o servidor compara (`ferramentas/divergencia.py`). Com 2 ou mais fontes concordando, a fala é a resposta extraída, montada no servidor (`divergencia.fala`). Só há divergência com 2 ou mais fontes (domínios distintos) dando respostas diferentes; aí a Wikipédia desempata: se coincide com uma delas, a fala usa só a Wikipédia; senão, o robô diz "Encontrei informações diferentes sobre isso na internet, então não posso afirmar."
- Clima: a resposta é montada no servidor (`clima.fala`) com os números do Open-Meteo, pelo dia e pelo aspecto da pergunta; o LLM não reescreve números.
- A voz lê o texto normalizado por `pipeline/voz.py` (moeda, %, °C, horas, datas, ordinais, números por extenso), com o dicionário `persona/pronuncias.toml`: `[pronuncias]` só na voz ("Pégasus", "I-F-G"), `[grafias]` também no texto do tablet e da memória ("Guiânia" → "Goiânia"). Fora as grafias, o tablet e a memória recebem o texto do LLM.
- Nenhuma ferramenta aceita URL do modelo. O texto externo é limpo (`limpeza.py`) e vai entre `DADOS EXTERNOS` e `FIM DOS DADOS EXTERNOS`; não entra na memória nem no registro (só nome, ok, ms e caracteres).
- SearXNG: `pegasus-busca.service` (Docker, imagem fixada pelo digest, só `127.0.0.1:8104`, sem root, sem GPU, SafeSearch estrito, DuckDuckGo/Brave/Bing/Wikipedia). Segredo em `~/.config/robo-pegasus/searxng.env`. O daemon Docker é compartilhado: só mexa no contêiner `pegasus-searxng`.
- User-Agent `RoboPegasus/0.1 (+URL do repositório)`, sem e-mail.

## Transparência orçamentária

- **Desligada por padrão** (`PEGASUS_TRANSPARENCIA`, 1 liga): desligada, toda pergunta de gastos recebe "Ainda não tenho esse dado…" e a coleta não roda (o `--teste` roda). **Ligada no servidor desde 2026-12-16**, depois da conferência de uma amostra contra o portal: o log de subida da API mostra `"transparencia": "ligada"`.
- "Quanto o câmpus gastou?", custeio (grupo 3), investimento (grupo 4), terceirizados, bolsas e auxílio estudantil (só totais por modalidade) e maiores fornecedores: fala montada pelo servidor (`pipeline/transparencia.py`), sem o LLM, com o valor **pago** (exercício + restos a pagar pagos no ano), arredondado, e o mês do pagamento mais recente no portal. O total falado (todas as UGs, desde 2026-12-17) é a soma dos grupos 3 e 4 e dos documentos sem grupo de ação conhecida (como 20RL; "Múltiplo" e "Sem informação" ficam fora), sem as ações de folha, aposentadoria e benefícios de servidores (`unidades.toml`, `[total_falado]`; o resto continua no banco), e por isso diz "sem contar salários" (a Reitoria paga a folha do IFG); ano sem investimento → "…o câmpus não pagou investimentos diretamente. Obras e equipamentos podem ser pagos pela Reitoria." Rótulos: "terceirizados" (37), "auxílios a estudantes" (18), "bolsas de pesquisa" (20). Não entra na memória.
- Dados: Portal da Transparência (despesa executada da UG 158432), coletados por `scripts/coletar_transparencia.py` (chave `PEGASUS_TRANSPARENCIA_CHAVE` no `pegasus.env`, nunca impressa; `--teste` mostra só HTTP e somas) para `~/.local/state/robo-pegasus/transparencia.db`, sem dados pessoais. UGs e categorias em `dados/transparencia/unidades.toml`. Timer `pegasus-transparencia.timer` **ativado** desde 2026-12-16 (terça, 02:30): empresas novas entram na revisão dos fornecedores com `revisado = false`.
- Fornecedores: só empresas aprovadas na revisão, **fora do Git**, em `~/.local/state/robo-pegasus/fornecedores.toml` no servidor (`PEGASUS_TRANSPARENCIA_FORNECEDORES`; no repositório só o modelo `dados/transparencia/fornecedores.exemplo.toml`), com `python -m scripts.revisar fornecedores` lá, sem commit e com reinício da API para valer, são citadas; a coleta semanal escreve nela e nunca bloqueia o `git pull`; MEI e pessoa física nunca. Total e ranking "a fornecedores" sem os elementos 18 e 20 e sem bancos (`dados/transparencia/intermediarios.toml`, raiz do CNPJ ou nome), que só recebem em nome de outros, nem previdência complementar e planos de saúde dos servidores (`beneficios.toml`: Funpresp, GEAP); fundações de apoio continuam. O ranking cita só os nomes dos aprovados entre os 3 maiores de verdade (nunca o 4º no lugar de um não aprovado; nenhum aprovado → só o total), sem valores; "quanto?" logo depois dá os valores (a última resposta vai de `Conversa` ao `Turno.anterior` e a `transparencia.responder`). Na janela de conversa (`PEGASUS_CONVERSA_S`, `Turno.na_conversa`, posto pela sessão), "e no ano passado?", "e em 2025?", "e este ano?" repetem o tipo da última resposta de transparência (`Conversa.ultimo_tipo`) para o novo ano; fora dela, a continuação dá o total.
- UGs novas (2026-12-16) em `unidades.toml`: Reitoria (158153, paga a folha do IFG; `artigo = "a"`), câmpus Anápolis (158522) e câmpus Goiânia Oeste (158641; o câmpus Goiânia é a 158430, fora). Conferência de 2026-12-17 (total bruto do banco contra a soma de `/despesas/recursos-recebidos` do portal, até 1% em 2025 e 2026): as três com `responde = true` (Goiânia Oeste depois de recoletar dezembro, que tinha 11, 14 e 15/12 vazios: 0,000%). As três com `cita_fornecedores = false`: o ranking dá só o total a fornecedores, sem nomes, até a revisão.
- Aviso de escopo montado das UGs com `responde = true` (`aviso_de_escopo`, em ordem alfabética; hoje "Tenho dados de gastos da Reitoria e dos câmpus Anápolis, Goiânia Oeste e Inhumas.", 5,4 s no Piper): IFG inteiro, câmpus fora das UGs ou UG não liberada → só o aviso, sem valor nenhum (nem o de outra unidade, nem a soma das unidades). Pergunta sem o nome ("quanto o câmpus gastou?") → "De qual câmpus?" (ver "Isonomia"). Opinião sobre gastos → frase de tema. Problema com a própria bolsa ou auxílio ("por que eu não recebi minha bolsa?"; `encaminhamento.problema_de_bolsa`: bolsa/auxílio + eu/meu/minha + verbo de problema (cort*, atras*, caiu, receb*, sumi*, parou…), em qualquer ordem, tolerando "Porque cortar o meu auxílio") → "Para isso, procure a Coordenação de Assistência Estudantil (CAE).", sem o LLM.
- Os 14 câmpus do IFG (`bloqueio.toml`, `[excecoes] campus_ifg`) são tirados da fala antes do bloqueio de entrada e do filtro de saída: "Senador Canedo" não é política. Mais de 45 dias sem dado novo (`PEGASUS_TRANSPARENCIA_MAX_DIAS`) → "Ainda não tenho esse dado…".
- Não confundir com a Plataforma IFG em Dados (descentralizações de crédito): ver `docs/plano.md`, "Transparência orçamentária".
- A bateria (`dados/avaliacao/transparencia.toml`) usa dados fictícios (`app/transparencia/exemplo.py`); `--transparencia-real` usa o banco da coleta.

## Base de conhecimento do câmpus

- **Resumo do câmpus e cursos** ("o que você sabe sobre o câmpus Inhumas?", "me fala do câmpus"; `pipeline/resumo.py`, intenções `resumo_campus` e `cursos`, fatos aprovados em `dados/cursos/` (`fatos_manuais.toml` prevalece; ids `cursos-<câmpus>-resumo|tecnicos|eja|graduacao|pos`), sem o LLM e sem gastos; o gasto só quando a pergunta é sobre dinheiro): "O câmpus Inhumas tem cursos técnicos, EJA e três graduações. Quer saber quais?" (6,3 s; a meta de 5 s não coube e a frase foi mantida). Na janela de conversa: "sim"/"quais?"/"quero" → "Técnicos, jovens e adultos ou graduação?"; "técnicos", "EJA", "graduação"/"superiores" → a lista (até 8,2 s); "não" → despedida (`resumo.recusa`, em `sessao._falar`). A continuação tolera como o Whisper ouve as respostas curtas ("Seem"/"Seen"/"Sin" = sim, "Cora"/"Corae"/"Quer" = quero, "E eu"/"É já"/"Eia" e "jovens e adultos" (ou "jovens", "adultos", "jovem e adulto") = EJA, "técnicos"/"graduação" com até 2 letras erradas) e aceita a resposta mesmo com confiança baixa da transcrição; resposta curta que não é nenhuma opção recebe "Técnicos, jovens e adultos ou graduação?" de novo, uma vez só (`resumo.repergunta`, `Conversa.menu_repetido`). "Quais os cursos técnicos?" (e superiores, EJA) dá a lista a qualquer momento. Unidade sem dados → "Ainda não tenho informações sobre o câmpus X." (3,2 s). "Quais cursos tem no câmpus Inhumas?" também recebe o resumo. A regra tolera até 2 palavras curtas de tropeço da transcrição antes do câmpus ("…sabe, só li o câmpus"), e `[inicio_da_fala]` corrige "só li o"/"sobre li o" (com qualquer pontuação no meio).
- **IFG** ("o que você sabe sobre o IFG?", "me fala do IFG", "o que é o IFG?"; intenção `ifg`): o fato manual aprovado `ifg-apresentacao`, "O IFG tem 14 câmpus e cursos gratuitos. Sobre qual câmpus você quer saber?" (5,6 s, frase pedida, mantida), sem o LLM; o nome do câmpus em seguida → resumo dele; "sim" → "De qual câmpus?"; "não" → despedida. Bateria `regressao_campus` (as 5 falas do tablet, em texto e `--voz`). Perguntas específicas ("quanto tempo dura Engenharia de Software?") vão aos fatos manuais de cada curso; os coletados do site que divergiam (Sistemas de Informação, Técnico em Informática) estão em `descartados`. Baterias `resumo_campus` e `cursos`.
- **Isonomia entre câmpus** (2026-12-17; `app/campi.py`, bateria `isonomia`, `testes/test_isonomia.py`): nenhum câmpus é o padrão. O câmpus de cada pergunta vem do nome dito, do menu de cursos em curso ou do câmpus da conversa (`Conversa.campus`, na janela); sem nenhum, o robô pergunta "De qual câmpus?" (1,3 s) e repete a pergunta pendente com o nome que vier (`Conversa.pendente`, até 6 palavras, aceita com confiança baixa). Vale para resumo, cursos e gastos. Câmpus sem dados → "Ainda não tenho informações sobre o câmpus X.", nunca os dados de outro. Toda lista falada de unidades vai em ordem alfabética (`campi.ordenar`). **Base de fatos:** todo fato revisado tem `campus` (chave de `campi` ou `"ifg"` para o instituto inteiro; no fato ou, nos coletados, na fonte em `fontes.toml`; fato revisado sem câmpus é erro de carga) e `conhecimento.buscar(campus=…)` filtra antes do corte; "câmpus/campus/campos" sem nome reconhecido, ou sem câmpus nenhum e só fatos de um câmpus ("onde fica a biblioteca?") → "De qual câmpus?". **Câmpus local** (`PEGASUS_CAMPUS_LOCAL`, hoje Inhumas no `pegasus.env`; vazio: nenhum; nome desconhecido é erro de subida; o log mostra `"campus_local"`): "aqui", "daqui", "neste/nesse/deste/desse câmpus" resolvem para ele em resumo, cursos, gastos e base de fatos (valem sobre o câmpus da conversa e respondem a "De qual câmpus?"); "o câmpus" sem nome também, mas só na base de fatos e numa pergunta sobre algo físico (biblioteca, sala, laboratório, setor, curso…: `llm._do_campus_local`). O resto continua "De qual câmpus?" ("quanto o câmpus gastou?"). **Voz:** os 14 nomes no fim do `WHISPER_PROMPT` (o começo ficou o de antes: com os nomes no começo, "câmpus Inhumas" virava "Campos em Umas") e as variações ouvidas em `[grafias]` ("campus já tá aí" → "câmpus Jataí", "Uaçu" → "Uruaçu"; as que são palavras comuns só depois de câmpus/campo(s)); o resumo aceita "campo" seguido do nome. Depois das grafias, `campi.corrigir_nome` (só na transcrição) troca até 3 palavras parecidas com um nome, logo depois de "câmpus/campus/campos/campo", pelo nome certo (chave fonética, até 1 ou 2 diferenças: "campus Lusiane" → "câmpus Luziânia", "campo Uruassu" → "câmpus Uruaçu"). Repetir nomes no `WHISPER_PROMPT` ("câmpus Uruaçu…") fez o Whisper ouvir Uruaçu no lugar de Inhumas: não repetir. **Experimentos de transcrição** (2026-12-17, `docs/experimentos_stt.md`, `scripts/experimento_stt.py`; produção sem mudança até a escolha): large-v3 em int8_float16 deu 202/216 contra 193 do turbo, com a mesma memória e +60 ms, e **está em produção** desde 2026-12-17 (`PEGASUS_WHISPER_MODELO=large-v3`, `PEGASUS_WHISPER_PRECISAO=int8_float16` no `pegasus.env`; API com 2,4 GB; a API roda offline, então modelo novo se baixa antes em `modelos/hub`); noisereduce piora com ruído. Bateria com voz real: `scripts/bateria_wav.py` sobre os WAVs do app em `servidor/dados/avaliacao/voz_real/` (fora do Git, só o `roteiro.toml` versionado). Bateria em voz (isonomia, regressão, resumo, independente, transparência): 177/208 → 191/210, sem piora nas categorias que não falam de câmpus. **Cursos dos outros 13 câmpus: sem fonte** (2026-12-17): cursos.ifg.edu.br ("Bot Detection") e www.ifg.edu.br (captcha da Radware) bloqueiam o coletor, e os microdados da Plataforma Nilo Peçanha também (dadosabertos.mec.gov.br responde com o desafio da Cloudflare; a API do dados.gov.br exige token). O coletor para e não contorna; os casos `isonomia_cursos` desses câmpus falham até haver dados.
- Pergunta sobre o câmpus (`conhecimento/assuntos.toml`: IFG, câmpus, cursos, calendário, NumbERS, "onde fica a biblioteca"…) nunca é respondida de memória.
- Pedido de outro setor (`conhecimento/encaminhamento.toml`) → "Para isso, procure a CORAE." (CAE, CIEE, Biblioteca Atena, coordenação do curso), sem o LLM.
- Senão, BM25 (`conhecimento/bm25.py`) nos fatos **revisados** de `servidor/dados/conhecimento/<fonte>/fatos.toml` e `fatos_manuais.toml` (o manual substitui pelo id; `descartados` nunca voltam); os 3 melhores com cobertura ≥ `PEGASUS_CONHECIMENTO_MIN` (0,5 das palavras distintivas) vão ao LLM como DADOS EXTERNOS, sem ferramentas. Sem fato e sem setor: "Ainda não tenho essa informação." (o robô nunca manda perguntar na recepção).
- Coletor `scripts/coletar_conhecimento.py` (URLs fixas em `dados/conhecimento/fontes.toml`, robots.txt, 1 req/s, User-Agent do projeto; para a fonte na proteção contra robôs do portal do IFG, sem contornar; bruto em `bruto/`, fora do Git). Fatos novos entram com `revisado = false`. Timer semanal `servidor/systemd/pegasus-coleta.timer`, **não ativado**. Interface do START em `conhecimento/start.py` (sem fonte ainda).
- Bateria de avaliação: `python -m scripts.avaliar` (19 categorias × 20 perguntas em `dados/avaliacao/`; `--tabela a.json b.json` compara). Resultados em `~/avaliacao/` no servidor. Testes pelo WebSocket (`scripts.cliente_ws`, `carga`, `comparar_modelos`…) usam o tablet `bateria` (ou um `teste-*`): os turnos deles vão ao `turnos.jsonl` com `"teste": true` e ficam fora do `registro.resumo` e do `pegasus-status`.
- Bateria independente: `python -m scripts.avaliar --arquivo independente [--voz]` (40 frases faladas; conjunto de teste, nunca exemplo).
- Classificador por sentido (`pipeline/sentido.py`, exemplos e limiares em `persona/intencoes.toml`, MiniLM multilíngue na CPU, ~5 ms): só quando as regras dão "livre". **Desligado por padrão** (liga com `PEGASUS_SENTIDO_MODELO`): na 1ª medição só deu falsos positivos; pendências para depois do piloto em `docs/plano.md`.

## App (`app/`)

**Estado: pronto (Fases 3 a 5).** Não tratar como pendência:

- Rosto animado completo em `app/lib/rosto/` (estados, emoções, boca pelo RMS, piscar). Desde 2026-12-16: só olhos e boca, sempre brancos (#FFFFFF, também o pontinho de espera do nome), sem nenhum texto na tela; estados e emoções mudam só a forma. Os avisos (sem permissão do microfone, queda da conexão ou token inválido, "Olhando…") ficam na linha de estado do topo da configuração (toque longo).
- Modo palavra: escuta contínua em ocioso com meio-duplex, sinal discreto de "à espera do nome", rosto desperta ao ouvir o nome (commits `7c7b19e`, `9cb9343`, `2e87528`).
- Mensagem `conversation` tratada (`conexao/protocolo.dart`, `robo.dart`): conversando com `timeout_ms` e esperando o nome mantêm o rosto atento (`c6b8617`, `715d20e`).
- Visão sob demanda (`camera/olhos.dart`): a câmera frontal liga só num `camera_request` (pergunta como "o que eu estou fazendo?"), tira 1 a 3 fotos e desliga; "Olhando…" aparece só na linha de estado da configuração. Nunca para despertar o robô nem para reconhecer pessoas.
- **Captura em teste** (2026-12-17, `audio/perfil_captura.dart`): seletor "Captura (teste)" na configuração com 4 perfis, A (atual: `voiceRecognition` + cancelamento de eco), B (`voiceRecognition` sem efeitos), D (eco, ruído e ganho) e E (`voiceCommunication`); o código vai no `hello` (`captura`) e o servidor o grava no `turnos.jsonl` com a confiança da transcrição. Microfone USB-C: procurado a cada abertura (`listInputDevices`, tipo `usb`); sem ele, o interno. A configuração mostra o microfone em uso.
- **Gravação de teste** (`audio/gravacao.dart`): liga no toque longo, com consentimento a cada vez (de quem fala e dos responsáveis, se menor); ponto vermelho discreto no canto enquanto grava (única marca fora do rosto, aprovada); desliga em 30 min, no fim da conversa e ao fechar o app. Cada fala vira um WAV de 16 kHz + `.txt` (captura, microfone e o que o Whisper ouviu) só no tablet, em `/sdcard/Android/data/<app>/files/gravacoes` (`adb pull`); nada vai ao servidor além da conversa normal; "Apagar gravações" na configuração; `allowBackup="false"`.
- wss:// com a CA interna do Caddy embutida; fechamentos 4009 e 4001 não reconectam sozinhos, 4013 espera mais (`3b1831e`, `ee5f61e`, `a46ec36`).

Pacotes previstos: `web_socket_channel`, `record`, `flutter_pcm_sound` (ou `flutter_sound`), `audio_session`, `rive`, `flutter_riverpod`, `wakelock_plus`, `permission_handler`. Confirme a versão atual de cada um antes de adicionar.

```bash
cd app
flutter pub get
flutter run          # tablet conectado via USB ou Wi-Fi
flutter analyze
flutter test
```

Regras do app:

- Uma única tela: o rosto em tela cheia, sem botões visíveis. Tocar na tela inicia a escuta.
- Estados do rosto: `ocioso`, `ouvindo`, `pensando`, `falando`, `desconectado`, mais uma emoção sobreposta (`neutro`, `feliz`, `triste`, `surpreso`, `pensativo`, `bravo`).
- A boca segue o volume (RMS) do áudio tocado, suavizado, com cerca de 50 ms de atraso para compensar o alto-falante.
- **Interrupção:** enquanto o robô fala, o áudio do microfone não vai ao servidor (para ele não ouvir a própria voz). No modo palavra o microfone fica aberto, com cancelamento de eco, e `audio/interrupcao.dart` percebe a fala por cima: o robô se cala, envia `listen_start` e o começo da fala. Limiares calibrados pelo log `[Interrupcao]` (logcat).
- **Despedida:** "tchau/até mais, Pegasus", "ok, Pegasus" e qualquer agradecimento ("obrigado", com ou sem o nome) encerram a conversa; ao agradecimento ele responde "De nada! Quando precisar, é só me chamar.". Depois só volta com o nome ("Oi, Pegasus").
- Reconexão automática com espera crescente quando a conexão cai.
- Só Android. Orientação travada e tela sempre ligada.

## Protocolo

A especificação completa fica em `docs/protocolo.md`, que é a fonte da verdade. Ao mudar o protocolo, atualize o documento, o servidor e o app no mesmo commit.

Resumo:

- Controle em JSON, áudio em quadros binários, na mesma conexão.
- Áudio de entrada: PCM 16 kHz, mono, 16 bits, blocos de 20 ms. Áudio de saída: PCM no formato nativo da voz (Piper: 22,05 kHz).
- Tablet → servidor: `hello`, `listen_start`, `listen_stop`, `abort`, áudio binário.
- Servidor → tablet: `state`, `stt`, `emotion`, `tts_start`, `tts_end`, áudio binário.
- `ping`/`pong` a cada 15 s.
- Emoções: o LLM usa a ferramenta `definir_emocao(emocao)`. O servidor converte em mensagem `emotion` e nunca envia marcações de emoção para a síntese de voz.
- Trava da emoção (`regras.emocao_do_llm`): a do LLM nunca é `bravo`, e `triste` só vale com sinal de tristeza na fala; senão vira `neutro`. Clima (neutro) e conta (feliz) têm emoção fixa. No app, `pensativo` não tem pálpebra caída nem boca para baixo.

## Metas

- Até **1,5 s** entre o fim da fala do usuário e o primeiro som da resposta, na rede local.
- Respostas curtas: o prompt de sistema limita a resposta a poucas frases, em linguagem adequada ao público.

## Fase atual

**Fases 0 a 5 concluídas:** servidor completo (VAD, STT, LLM, TTS em fluxo, emoção, memória, palavra de ativação, robustez), app com rosto, ferramentas de internet prontas e publicado em `wss://…/pegasus/ws` pelo Caddy.

**Próxima: Fase 6, piloto.** Detalhes em `docs/plano.md`.

**Próximos passos depois do piloto:** RAG (START) e fine-tuning LoRA do LLM.

**Troca de LLM em avaliação:** Qwen3.5 9B FP8 (`RedHatAI/Qwen3.5-9B-FP8-dynamic`) no lugar do 27B, ainda dependendo da comparação (`servidor/scripts/comparar_modelos.py`). Perfis em `servidor/llm/*.env` (modelo, `--gpu-memory-utilization` e MiB exigidos), escolhidos pelo link `~/.config/robo-pegasus/llm.env`, que vale sobre o `pegasus.env`. Trocar: `pegasus-modelo 9b` ou `pegasus-modelo 27b` (só com 0 tablets; reinicia vLLM e API). Em 2026-12-02 o 9B passou a ser o perfil em uso, porque o 27B não cabe na 5090 junto com o Ollama do SciTech; a comparação completa com o 27B ainda falta.
