# E0 — Auditoria do estado atual

- **Etapa:** 0 (auditoria preliminar). Nada foi instalado, baixado ou alterado no servidor.
- **Data:** 2026-12-20.
- **Commit de referência:** `05558ce2d4eb883974521f5fb68479bf439a87c7` (2026-12-17). O servidor está nesse commit, sem diferenças com `origin/main` (`git rev-list --left-right --count HEAD...origin/main` → `0 0`).
- **Branch dos entregáveis:** `experimentos/selecao-llm`.

Legenda: **[F]** fato verificado (arquivo, comando ou log); **[M]** medição existente (anterior a esta etapa); **[E]** estimativa; **[H]** hipótese; **[I]** interpretação.

## 1. Procedimentos executados

Somente leitura, por SSH (host `numbers`):

| O quê | Comando (resumido) |
| --- | --- |
| GPU e processos | `nvidia-smi --query-gpu=...`, `nvidia-smi --query-compute-apps=...`, `ps -o user,etime,comm` |
| Serviços | `systemctl --user is-active pegasus-llm pegasus-api pegasus-busca scitechear-api scitechear-worker` |
| Ollama | `curl 127.0.0.1:11434/api/ps` |
| Versões | `importlib.metadata.version(...)` no `.venv` |
| Configuração efetiva do vLLM | `journalctl --user -u pegasus-llm` (linha `non-default args`, memória, KV) |
| Métricas do vLLM | `curl 127.0.0.1:8101/metrics` |
| Estado da API | `curl 127.0.0.1:8100/status` |
| Turnos registrados | leitura de `~/.local/state/robo-pegasus/turnos.jsonl*` (só tempos e contagens) |
| Unidades instaladas × repositório | `diff ~/.config/systemd/user/pegasus-*.service servidor/systemd/...` → iguais |
| Disco | `df -h /data /`, `du -sh modelos` |
| Testes | `pytest -q` no `.venv` do servidor (resultado na seção 9) |

Não lidos: `pegasus.env` (só as chaves `PEGASUS_PORTA_LLM` e `PEGASUS_PORTA_API`, com `sed`, como fazem os scripts do projeto), `/proc/*/environ`, qualquer arquivo do SciTech Ear.

Arquivos examinados: `CLAUDE.md`, `docs/{plano,protocolo,ferramentas,licencas}.md`, `servidor/app/{config.py,aquecimento.py,sessao.py}`, `servidor/app/pipeline/{llm.py,stt.py,regras.py,turno.py,visao.py,frases.py}`, `servidor/llm/*.env`, `servidor/systemd/*.service`, `servidor/scripts/{comparar_modelos,avaliar,carga,vllm_serve}.py`, `servidor/scripts/{pegasus-ligar,pegasus-modelo}`, `servidor/dados/avaliacao/` (27 arquivos), `servidor/testes/` (46 arquivos).

## 2. Infraestrutura [F]

| Item | Valor |
| --- | --- |
| Host | `numbersia`: AMD Ryzen Threadripper 9980X (64 núcleos, 128 threads), 125 GiB de RAM (111 GiB disponíveis) |
| GPU usada | índice 1, RTX 5090, UUID `GPU-6ce94312-…ab14`, 32.607 MiB, limite de potência de 575 W, driver 590.48.01 |
| GPU0 | `Unable to determine the device handle for GPU0: 0000:21:00.0: Unknown Error` (com defeito; não usar) |
| Disco | `/data`: 407 GB livres (74% em uso); `/`: 13 GB livres (87% em uso). `modelos/` ocupa 40 GB |
| Uso da GPU em 2026-12-20 20:52 UTC | 17.613 MiB: `VLLM::EngineCore` (PID 2828858, 15.196 MiB, no ar há 4 dias e 10 h) e API do Pegasus com o Whisper (PID 2934072, 2.402 MiB). Temperatura 33 °C, 5,4 W em repouso |
| SciTech Ear | `scitechear-api` e `scitechear-worker` **inativos**; o Ollama não respondeu em `:11434`. Nenhum processo do SciTech na GPU nesse momento |

## 3. Software [F]

| Pacote | Versão |
| --- | --- |
| Python | 3.12.3 |
| vllm | 0.33.0 |
| torch | 2.14.0 (CUDA 13.0, cuDNN 9.24) |
| transformers | 5.20.2 |
| flashinfer-python | 0.7.2.post1 (amostrador desligado: `VLLM_USE_FLASHINFER_SAMPLER=0`, segundo o `CLAUDE.md`) |
| compressed-tensors | 0.17.0 |
| triton | 3.8.0 |
| faster-whisper / ctranslate2 | 1.2.1 / 4.9.0 |
| piper-tts | 1.8.0 |
| openai (cliente) | 3.49.0 |
| fastapi | 0.136.3 |

A suíte de testes não roda no Mac: `uv sync` falha porque `nvidia-cublas-cu12` não tem wheel para macOS arm64. Os testes só rodam no servidor.

## 4. LLM em produção [F]

| # | Item | Valor | Fonte |
| --- | --- | --- | --- |
| 1 | Modelo | `RedHatAI/Qwen3.5-9B-FP8-dynamic`, `revision=main` (o perfil cita a revisão `790f057`, mas o vLLM não fixa revisão) | log do vLLM; `servidor/llm/qwen3.5-9b.env:5` |
| 2 | Quantização | FP8 W8A8 dinâmico (compressed-tensors); `dtype=bfloat16` nas partes não quantizadas (embeddings de 248 mil tokens em bf16) | log; comentário do perfil |
| 4 | Argumentos do vLLM | `--gpu-memory-utilization 0.45 --max-model-len 8192 --max-num-seqs 8 --enable-auto-tool-choice --tool-call-parser qwen3_coder --prefix-match-unit 16 --max-num-batched-tokens 2048 --limit-mm-per-prompt.image.count 4 (.width/.height 512) --mm-processor-kwargs.size.longest_edge 262144 --limit-mm-per-prompt.video.count 0 --mm-processor-cache-gb 1` | `servidor/systemd/pegasus-llm.service`; `qwen3.5-9b.env`; log `non-default args` |
| 4 | Backend de atenção | `FLASH_ATTN`; CUDA graphs PIECEWISE e FULL | log |
| 5 | Memória do vLLM | pesos com o codificador de visão 12,65 GiB; consumo (pesos + fora do torch) 12,86 GiB; ativação de pico 0,43 GiB; CUDA graphs 0,06 GiB; KV disponível 0,82 GiB | log de 2026-12-16 11:00 |
| 5 | Memória por processo (nvidia-smi) | vLLM 15.196 MiB; Whisper e API 2.402 MiB; total na GPU 17.613 MiB | nvidia-smi |
| 6 | Contexto | 8.192 tokens por pedido; cache KV de **15.701 tokens** → "Maximum concurrency for 8,192 tokens per request: 1.92x" | log |
| 7 | Cache de prefixo | `enable_prefix_caching=True`, `Mamba cache mode … 'align'`, `enable_mamba_shared_prefix_checkpoint=False`, **bloco de atenção de 576 tokens** (o `CLAUDE.md` diz 832). Mais o aquecimento a cada 60 s (`servidor/app/aquecimento.py:29`) | `/metrics` (`cache_config_info`); log |
| 8 | Template e parser | template do próprio checkpoint; parser `qwen3_coder` (chamadas em XML `<function=…>`). O vLLM avisa que o template exige a mensagem de sistema primeiro | log |
| 9 | Thinking | desligado em toda chamada: `chat_template_kwargs: {"enable_thinking": false}` | `servidor/app/pipeline/llm.py:41`; `aquecimento.py:68` |
| 10 | Visão | o tablet manda de 1 a 3 JPEG; a API reduz para no máximo 512×512 (`thumbnail`, JPEG com qualidade 85) e o vLLM aceita até 4 imagens | `servidor/app/pipeline/visao.py:21,117-119` |
| — | Geração | `max_tokens=150`, `temperature=0.7` (padrões; o valor efetivo vem do `pegasus.env`, não lido); extração de respostas: `temperature=0`, `max_tokens=150`; emoção: `tool_choice` nomeado, `temperature=0.3`, `max_tokens=64`. Sem `seed` | `config.py:201-202`; `llm.py:119-120,255-256,790-793` |
| — | Memória da conversa | 6 turnos anteriores, zerada depois de 180 s sem conversa (padrões) | `config.py:203-204` |

## 5. Whisper [F]

- `faster-whisper large-v3` (CTranslate2, `Systran/faster-whisper-large-v3`), `compute_type=int8_float16`, na 5090, `language=pt`, `beam_size=1`, `vad_filter=False` (o corte é feito antes pelo Silero), `condition_on_previous_text=False`, `initial_prompt` com o vocabulário do câmpus (`servidor/app/pipeline/stt.py:44-96`; `config.py:132,207-214`).
- O processo da API ocupa 2.402 MiB na GPU [F].
- O modelo e a precisão vêm do `pegasus.env` (não lido), segundo o `CLAUDE.md`. O log de subida da API que mostra a configuração efetiva só traz linhas de novembro (`large-v3-turbo`, float16). **Pendente:** confirmar a configuração efetiva sem ler o `pegasus.env`, por um endpoint ou por um log de subida novo.

## 6. Comportamento em produção

### 6.1 Métricas do vLLM desde a última subida (2026-12-16) [M]

- `prompt_tokens_total` 18.482.189; `generation_tokens_total` 183.808.
- `request_success_total`: `stop` 4.909, `length` 24.688, `abort` 0, `error` 0; `num_preemptions_total` 0.
- `prefix_cache_hits/queries` = 16.961.920 / 18.486.592 = **91,8%**.
- **[I]** A taxa está inflada. Os 24.688 pedidos terminados por `length` são, na maioria, os aquecimentos (`max_tokens=1`, a cada 60 s, um por prefixo fixo), e eles dominam os tokens de entrada. A taxa de acerto **dos turnos reais** não pode ser separada pelas métricas agregadas. É preciso medi-la por pedido (Etapa 8).

### 6.2 Turnos registrados (`turnos.jsonl*`) [M]

- 1.657 turnos reais e 485 de teste, de 2026-11-12 a 2026-12-17.
- Por caminho: 1.002 turnos com LLM e sem ferramenta, 326 com LLM e ferramenta, e 329 sem tempos de LLM (respostas determinísticas).
- `GET /status` (desde a última subida da API): 31 turnos, do fim da fala ao primeiro áudio com mediana de 720 ms, p90 de 796 ms e máximo de 839 ms.
- **Limitação [F]:** os arquivos misturam o 27B (novembro) e o 9B (desde 2026-12-02), e os turnos antigos não têm o campo `regra` (contam como "livre"). Não servem de linha de base por modelo; servem só como ordem de grandeza. A visão tem mediana de ~3,1 s até a resposta, porque inclui a captura das fotos no tablet.

## 7. Limitações dos scripts de avaliação existentes [F, com interpretação]

| Script | O que faz | Limitação para esta seleção |
| --- | --- | --- |
| `scripts/avaliar.py` | ~19 categorias × 20 perguntas (`dados/avaliacao/*.toml`) pelo `turno.falar` real, em texto ou com `--voz` (Piper → Whisper) | (1) As regras determinísticas respondem boa parte dos casos. Os acertos não isolam o LLM, e o registro não marca o caminho executado em cada caso. (2) A latência vai do fim da transcrição ao primeiro áudio pronto: sem VAD, sem Whisper (no modo texto) e sem a rede. (3) A voz é sintética, sem ruído. (4) Não há repetição, intervalo de confiança nem ordem alternada. (5) O critério de "acerto" é por palavras-chave, sem avaliação humana |
| `scripts/comparar_modelos.py` | 30 perguntas fixas (6 grupos), de ponta a ponta pelo WebSocket, com voz do Piper | (1) São só 30 perguntas, 5 por grupo: amostra pequena demais para decidir. (2) Exige trocar o perfil de produção (`pegasus-modelo`), sem perfis paralelos. (3) Grava as frases, mas a qualidade é conferida à mão, sem protocolo cego |
| `scripts/carga.py` | N tablets simulados com WAVs reais em tempo real | É a base certa para a concorrência de sessões completas. Mede só a latência até o primeiro áudio e a memória; não lê o `/metrics` do vLLM (fila, cache, preempção) nem energia |
| `scripts/medir_ferramentas.py` | Mede ferramentas e latência | Não confere o schema dos argumentos nem separa erro do modelo de erro do parser |
| Todos | — | Não existe bateria **direta na API do modelo** (sem regras, sem corte de frases), nem de visão com imagens fixas, nem de prompt injection indireto em dados recuperados. Também não há registro de energia |

Ponto crítico para a metodologia: **o servidor corta toda resposta em no máximo `frases_max` frases** (`servidor/app/pipeline/turno.py:338,383`). A "aderência ao limite de 2 frases" medida no sistema integrado é garantida pelo servidor e não mede o modelo; ela só pode ser medida na avaliação isolada. Da mesma forma, a emoção do LLM passa pela trava `regras.emocao_do_llm`, e o filtro de saída troca respostas inteiras.

## 8. Divergências entre a documentação e a implementação

| # | Documento | Diz | Realidade | Fonte |
| --- | --- | --- | --- | --- |
| D1 | `CLAUDE.md`, "Implantação", cache de prefixo | bloco de 832 tokens | bloco de atenção de **576** tokens no 9B com visão; o vLLM também liga o "Mamba cache mode align" por padrão, que pode tornar o aquecimento desnecessário **[H]** | log; `/metrics` |
| D2 | `CLAUDE.md`, tabela "Servidor" | LLM = Qwen3.8 27B; "o vLLM ocupa ~26 GB da GPU1" | 9B FP8, ~15 GB | perfil em uso: `llm.env → qwen3.5-9b.env` |
| D3 | `CLAUDE.md`, "Ferramentas (emoção)" | as chamadas em XML vêm do "template do Qwen3.8" | o template do Qwen3.5 também emite `<function=…>` | relatório E1 |
| D4 | `servidor/scripts/pegasus-ligar:9` | reserva para o "Whisper large-v3-turbo em float16 (2592 MiB)" | large-v3 em int8_float16, 2.402 MiB: a reserva continua suficiente, mas o comentário está desatualizado | nvidia-smi |
| D5 | `servidor/llm/qwen3.5-9b.env` | "revisão 790f057" | o vLLM carrega `revision=main` (sem fixação) | log |
| D6 | `config.py:207-210` | padrões `large-v3-turbo`/`float16` | a produção usa outros valores pelo `pegasus.env` (segundo o `CLAUDE.md`) | — |
| D7 | Protocolo (este pedido), §3 | Pegasus e SciTech Ear nunca rodam ao mesmo tempo | o `CLAUDE.md` e o perfil de 9B foram dimensionados para conviver com o Ollama do SciTech (0,45 da GPU). Hoje o SciTech está inativo, mas os seus serviços podem subir sob demanda | `CLAUDE.md`; `qwen3.5-9b.env:9-15` |
| D8 | Protocolo, §3 | o Pegasus é o único consumidor do LLM | o vLLM do Pegasus também deve servir o painel orçamentário, em desenvolvimento em outra sessão, segundo uma decisão registrada em 2026-12-16. Qualquer troca ou reinício afeta o painel | memória do projeto |

## 9. Testes automatizados [F]

`../.venv/bin/python -m pytest -q -p no:cacheprovider` no servidor, commit `05558ce`: **1.590 aprovados em 90,4 s**, nenhuma falha. São testes de unidade e integração com o LLM simulado. Não medem a qualidade do modelo.

## 10. Riscos e condicionantes para as próximas etapas [I]

1. A premissa "o Pegasus pode usar toda a 5090" depende de uma regra operacional que hoje não existe no código: o `pegasus-ligar` só verifica a memória livre. Antes de qualquer experimento acima de 0,45 é preciso (a) confirmar a ausência do SciTech e do Ollama no momento e (b) combinar com o responsável uma janela em que o SciTech não seja iniciado.
2. Trocar o vLLM de produção interrompe o robô e o painel orçamentário. Os experimentos devem usar **outra porta e outro processo do vLLM**, com o de produção desligado durante a janela (a GPU não comporta dois).
3. Há 13 GB livres em `/`. Os downloads devem ir para `/data` (407 GB livres), em `HF_HOME` separado do de produção.
4. Os candidatos que exigem um vLLM mais novo que o 0.33 (ex.: Qwen4) pedem um venv separado (Etapa 3, com aprovação).
