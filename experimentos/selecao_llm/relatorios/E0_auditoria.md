# E0 — Auditoria do estado atual

- **Revisão 4** (2026-12-20, ponto de controle A1): a §3.2 foi alinhada ao novo procedimento de restauração (terceiro parecer, P3.1). A rastreabilidade está em [../auditoria/resposta_parecer_A.md](../auditoria/resposta_parecer_A.md).
- **Revisões anteriores:** 3 (commit `ab3d958`), 2 (commit `516a7ba`) e 1 (commit `fb05fd0`).
- Nada foi instalado, baixado ou alterado no servidor. Todas as consultas foram somente de leitura.
- **Commit de referência do Pegasus:** `05558ce2d4eb883974521f5fb68479bf439a87c7` (2026-12-17). O servidor está nesse commit, sem modificações locais e sem diferenças com `origin/main`.

**Legenda:** **[F]** fato verificado (arquivo, comando ou log); **[M]** medição existente, anterior a esta etapa; **[E]** estimativa; **[H]** hipótese; **[I]** interpretação.

**Unidades:**
- memória da GPU: MiB (nvidia-smi) e GiB (vLLM). 1 GiB = 1.024 MiB = 1,0737 GB;
- disco e RAM pelo `df -h`, `du -h` e `free -g`: GiB (prefixo binário; o `df` escreve "G");
- tamanhos de checkpoints no Hugging Face: GB decimal (10⁹ bytes).

## 1. Procedimentos executados

Somente leitura, por SSH no host `numbers`:

| O quê | Comando (resumido) |
| --- | --- |
| GPU e processos | `nvidia-smi --query-gpu=…`, `nvidia-smi --query-compute-apps=…`, `ps -o user,etime,comm` |
| Serviços | `systemctl --user is-active pegasus-llm pegasus-api pegasus-busca scitechear-api scitechear-worker`; `systemctl --user show … -p ActiveEnterTimestamp -p MainPID` (só nas unidades do Pegasus) |
| Versões | `importlib.metadata.version(...)` no `.venv` |
| Configuração efetiva do vLLM | `journalctl --user -u pegasus-llm` (linha `non-default args`, memória, KV) |
| Configuração efetiva da API | `journalctl --user -u pegasus-api` (a linha `pegasus: configuração`, que a API registra na subida, sem segredos: `config.resumo`) |
| Revisão do modelo carregado | `modelos/hub/models--RedHatAI--Qwen3.5-9B-FP8-dynamic/refs/main` e `snapshots/` (com `stat`); API de commits do Hugging Face |
| Métricas do vLLM | `curl 127.0.0.1:8101/metrics` |
| Clientes do vLLM | `ss -tnp` (conexões para a porta 8101); caminhos HTTP no log do vLLM |
| Estado da API | `curl 127.0.0.1:8100/status` |
| Turnos registrados | `~/.local/state/robo-pegasus/turnos.jsonl*` (só tempos e contagens) |
| Unidades instaladas × repositório | `diff ~/.config/systemd/user/pegasus-*.service servidor/systemd/...` → iguais |
| Disco | `df -h /data /`; `du -sh modelos ~/.cache/*` |
| Testes | `pytest -q` no `.venv` do servidor |

### 1.1 Restrição sobre o SciTech Ear e desvios anteriores

**Restrição absoluta** (coordenador, 2026-12-20; prevalece sobre qualquer instrução anterior): o SciTech Ear está fora do escopo. Sobre ele, só são permitidos:
- `systemctl --user is-active scitechear-api scitechear-worker`;
- a ocupação da GPU pelo `nvidia-smi`.

É proibido:
- ler código, arquivos, configurações, bancos ou logs do SciTech;
- consultar as APIs dele ou a do Ollama;
- fazer buscas recursivas em diretórios que contenham arquivos dele;
- alterar ou interferir nos serviços, unidades, contêineres, dependências, modelos ou processos dele.

**Desvios ocorridos antes da restrição**, registrados por transparência e **não repetidos**:

| # | Quando | O que foi feito | Por que extrapola | Efeito |
| --- | --- | --- | --- | --- |
| DV1 | revisão 1 (2026-12-20) | uma consulta HTTP de leitura ao endpoint de estado do Ollama (porta local do serviço), para saber se havia modelo carregado | consulta à API do Ollama, que serve ao SciTech | nenhuma resposta; nada alterado. O resultado ("não respondeu") foi retirado dos documentos |
| DV2 | revisão 2 (2026-12-20) | uma busca recursiva por um número de porta em `/data/projects/leandro/`, para saber se o painel usava o vLLM. As pastas do SciTech foram filtradas só **na saída**, então o comando percorreu os arquivos delas | busca recursiva em diretórios com arquivos do SciTech | nenhum conteúdo do SciTech apareceu nem foi registrado; nada alterado |

A partir desta revisão, todo procedimento sobre o SciTech se limita aos dois comandos permitidos, e nenhuma busca percorre diretórios que contenham arquivos dele.

No Mac, também somente leitura: busca por referências ao vLLM do Pegasus no repositório do painel orçamentário (`~/Projetos/projetoIFG-em-Dados`), sem abrir arquivos `.env`.

Não lidos: `pegasus.env`, exceto as chaves `PEGASUS_PORTA_LLM` e `PEGASUS_PORTA_API`, extraídas com `sed` como fazem os scripts do projeto. Também não foram lidos `/proc/*/environ` nem os arquivos do SciTech Ear.

Arquivos examinados:
- `CLAUDE.md` e `docs/{plano,protocolo,ferramentas,licencas}.md`;
- `servidor/app/{config.py,aquecimento.py,sessao.py,seguranca.py,registro.py,main.py}`;
- `servidor/app/pipeline/{llm.py,stt.py,regras.py,turno.py,visao.py,frases.py}`;
- `servidor/llm/*.env` e `servidor/systemd/*.service`;
- `servidor/scripts/{comparar_modelos,avaliar,carga,vllm_serve,tokens}.py` e `servidor/scripts/{pegasus-ligar,pegasus-modelo}`;
- `servidor/dados/avaliacao/` (27 arquivos) e `servidor/testes/` (46 arquivos).

## 2. Infraestrutura [F]

| Item | Valor |
| --- | --- |
| Host | `numbersia`: AMD Ryzen Threadripper 9980X (64 núcleos, 128 threads), 125 GiB de RAM (111 GiB disponíveis) |
| GPU usada | índice 1, RTX 5090, UUID `GPU-6ce94312-…ab14`, **32.607 MiB (31,84 GiB)**, limite de 575 W, driver 590.48.01 |
| GPU0 | `Unable to determine the device handle for GPU0: 0000:21:00.0: Unknown Error` (com defeito; não usar) |
| Disco | `/data`: 407 GiB livres (74% em uso). `/`: **13 GiB livres** (87% em uso). `modelos/`: 40 GiB. Já ficam no `/`: `~/.cache/huggingface` (4,5 GiB), `~/.cache/uv` (1,9 GiB) e `~/.cache/vllm` (476 MiB) |
| Uso da GPU (2026-12-20 20:52 UTC) | 17.613 MiB (17,20 GiB): `VLLM::EngineCore` (PID 2828858, 15.196 MiB = 14,84 GiB, no ar desde 2026-12-16 10:59 UTC) e API do Pegasus com o Whisper (PID 2934072, 2.402 MiB = 2,35 GiB, no ar desde 2026-12-17 23:34 UTC). 33 °C, 5,4 W em repouso |
| SciTech Ear | `scitechear-api` e `scitechear-worker` **inativos** (`systemctl --user is-active`). Na GPU, só os dois processos do Pegasus (`nvidia-smi`) |

## 3. Requisito operacional: exclusividade entre Pegasus e SciTech Ear

### 3.1 Requisito (determinação do coordenador, 2026-12-20)

**Pegasus e SciTech Ear nunca rodam ao mesmo tempo.** Com o Pegasus no ar, a RTX 5090 (31,84 GiB) é inteira dele e dos seus componentes (vLLM, Whisper e margem). A configuração de convivência com o Ollama, que levou o 9B a 0,45 da GPU, é **histórica** e deixa de ser uma restrição vigente. Ela continua sendo, porém, a configuração em produção até uma mudança autorizada (B0 no E2).

### 3.2 Proteção do lado do Pegasus (proposta só documental)

**Nada foi implementado nem alterado.** Toda proteção futura fica **exclusivamente do lado do Pegasus**. Nenhuma proposta pressupõe alteração, integração ou adesão do SciTech Ear.

**Limitação declarada: o Pegasus não consegue garantir exclusão mútua bilateral.** Sem um mecanismo externo autorizado pelo coordenador (por exemplo, uma regra administrativa ou uma ferramenta de gerência da infraestrutura), o Pegasus só consegue:
- **não subir** quando detecta conflito;
- **cancelar a própria operação** quando um conflito aparece durante o uso.

Ele não consegue impedir que o SciTech Ear seja iniciado.

Verificações permitidas e as únicas usadas:
- `systemctl --user is-active scitechear-api scitechear-worker` (as unidades já identificadas);
- `nvidia-smi --query-compute-apps=pid,process_name,used_memory --format=csv` (listagem completa, por causa da GPU0) e `--query-gpu=index,memory.used,memory.total`.

**Camadas propostas, todas do lado do Pegasus:**

1. **Verificação antes de subir.** Um `ExecStartPre=` nas unidades `pegasus-llm` e `pegasus-api`, no `pegasus-ligar` e no início de cada janela experimental. Recusa a subida se:
   - qualquer das duas unidades do SciTech estiver `active`;
   - o `nvidia-smi` mostrar na 5090 um processo cujo PID não seja do Pegasus;
   - a verificação não puder ser feita ou der resultado inconclusivo (erro, timeout, estado de transição como `activating`/`deactivating`, `failed`, UUID da 5090 ausente na listagem).

   A falta de memória continua sendo verificada pelo `pegasus-ligar`, mas **memória livre suficiente nunca autoriza coexistência**. A definição exata é a função `verificar_exclusividade` (E2, §4.2).
2. **Vigia durante o uso.** Um temporizador do Pegasus, a cada 30 s, repete as duas verificações.
   - Na produção, só registra e avisa o coordenador.
   - Numa janela experimental, **cancela a operação experimental**: para só as unidades de inferência experimentais (`pegasus-exp-*`) e invalida a execução.
   - **A restauração da produção** (E2, §4.3, R6), por qualquer caminho, inclusive o `trap` e o temporizador de segurança, só acontece depois de uma nova verificação com resultado livre, repetida logo depois da subida. Com conflito ou resultado inconclusivo, a produção **fica desligada**, o coordenador é avisado e não há nova tentativa automática.
   - As unidades de supervisão (`pegasus-sup-*`) são separadas das de inferência e só param no fim, depois da restauração.
   - **Nunca** encerra, reinicia ou altera processos de outro projeto.
3. **Responsabilidade:** quem autoriza as janelas e garante a exclusividade do lado administrativo é o coordenador (Q1). Qualquer proposta de gerência compartilhada da infraestrutura fica só no papel até autorização expressa.

**Risco residual:** o SciTech pode ser iniciado entre duas verificações. A vigia o detecta em até 30 s e cancela o experimento. Em produção, a convivência na mesma GPU pode faltar memória para um dos dois, e isso não pode ser evitado pelo lado do Pegasus.

## 4. Software [F]

| Pacote | Versão |
| --- | --- |
| Python | 3.12.3 |
| vllm | 0.33.0 (já saíram o 0.34.0 e o 0.35.0; ver E1, seção 5) |
| torch | 2.14.0 (CUDA 13.0, cuDNN 9.24) |
| transformers | 5.20.2 |
| flashinfer-python | 0.7.2.post1 (amostrador desligado: `VLLM_USE_FLASHINFER_SAMPLER=0`, segundo o `CLAUDE.md`, porque o JIT falha) |
| compressed-tensors | 0.17.0 |
| triton | 3.8.0 |
| faster-whisper / ctranslate2 | 1.2.1 / 4.9.0 |
| piper-tts | 1.8.0 |
| openai (cliente) | 3.49.0 |
| fastapi | 0.136.3 |

A suíte de testes não roda no Mac: `uv sync` falha porque `nvidia-cublas-cu12` não tem wheel para macOS arm64. Só roda no servidor.

## 5. LLM em produção [F]

| # | Item | Valor | Fonte |
| --- | --- | --- | --- |
| 1 | Modelo | `RedHatAI/Qwen3.5-9B-FP8-dynamic` | log do vLLM; `servidor/llm/qwen3.5-9b.env:5` |
| 14 | **Revisão carregada** | **`b7b02b9b0e128b5961be3226ce85d71cd52a94a7`** (ver o detalhe abaixo) | cache do HF; log |
| 2 | Quantização | FP8 W8A8 dinâmico (compressed-tensors, "float-quantized"); codificador de visão e embeddings não quantizados (bf16); pesos de MTP presentes no checkpoint (`model_mtp.safetensors`), sem uso em produção (`speculative_config=None`) | `config.json` da revisão; log |
| 4 | Argumentos do vLLM | `--gpu-memory-utilization 0.45 --max-model-len 8192 --max-num-seqs 8 --enable-auto-tool-choice --tool-call-parser qwen3_coder --prefix-match-unit 16 --max-num-batched-tokens 2048 --limit-mm-per-prompt.image.count 4 (.width/.height 512) --mm-processor-kwargs.size.longest_edge 262144 --limit-mm-per-prompt.video.count 0 --mm-processor-cache-gb 1` | unidade; perfil; log `non-default args` |
| 4 | Backend | atenção `FLASH_ATTN`; CUDA graphs PIECEWISE e FULL | log |
| 5 | Memória do vLLM (log) | pesos com a visão 12,65 GiB; consumo (pesos + fora do torch) 12,86 GiB; ativação de pico 0,43 GiB; CUDA graphs 0,06 GiB; KV 0,82 GiB; fração 0,45 × 31,36 GiB = 14,11 GiB | log de 2026-12-16 11:00 |
| 5 | Memória por processo (nvidia-smi) | vLLM 15.196 MiB (14,84 GiB); Whisper e API 2.402 MiB (2,35 GiB) | nvidia-smi |
| 6 | Contexto | 8.192 tokens por pedido; KV de **15.701 tokens** ("Maximum concurrency for 8,192 tokens per request: 1.92x") | log |
| 7 | Cache de prefixo | `enable_prefix_caching=True`; "Mamba cache mode … 'align'"; `enable_mamba_shared_prefix_checkpoint=False`; bloco de atenção de **576 tokens**; aquecimento a cada 60 s (`app/aquecimento.py:29`) | `/metrics` (`cache_config_info`); log |
| 8 | Template e parser | template do checkpoint (com `tools`, `<function=…>`, `enable_thinking`); parser `qwen3_coder`; o vLLM avisa que o template exige a mensagem de sistema primeiro | log; `chat_template.jinja` |
| 9 | Thinking | desligado em toda chamada: `chat_template_kwargs: {"enable_thinking": false}` | `app/pipeline/llm.py:41`; `aquecimento.py:68` |
| 10 | Visão | o tablet manda de 1 a 3 JPEG; a API reduz para no máximo 512×512 (`thumbnail`, JPEG 85); o vLLM aceita até 4 imagens | `app/pipeline/visao.py:21,117-119` |
| — | Geração | `max_tokens` 150 e `temperature` 0,7 (padrões do código; o valor efetivo, se sobrescrito no `pegasus.env`, não aparece no log de configuração); extração: `temperature=0`, `max_tokens=150`; emoção: `tool_choice` nomeado, `temperature=0.3`, `max_tokens=64`. Sem `seed`, `top_p` nem `top_k` explícitos (valem os padrões do vLLM e o `generation_config.json` do checkpoint) | `config.py:201-202`; `llm.py:119-120,255-256,790-793` |
| — | Emoção em paralelo | `emocao_modo: paralelo`: um turno com LLM pode gerar **mais de um pedido** ao vLLM (resposta, emoção e, com busca, a extração) | log de configuração |
| — | Memória da conversa | 6 turnos anteriores, zerada depois de 180 s sem conversa | log (`memoria_turnos`); `config.py:204` |
| — | Sessões | **`max_sessoes: 4`**: no máximo 4 tablets ao mesmo tempo em produção | log de configuração; `config.py:242` |

**Revisão carregada (item 14), em detalhe [F]:**
- O cache tem duas revisões: `790f0576…` (baixada em 2026-11-29) e `b7b02b9b…` (2026-12-07 15:03 UTC). O `refs/main` aponta para a `b7b02b9b…`.
- O vLLM subiu com `revision=main` em 2026-12-16, depois dessa atualização, e a API roda offline. Por isso o `main` resolveu para a `b7b02b9b…`.
- No Hugging Face, o `main` atual também é a `b7b02b9`, com o commit de 2026-12-02 "Sync tokenizer/processor files with base model Qwen/Qwen3.5-9B". Os pesos não mudaram nesse commit; mudaram os arquivos do tokenizador e do processador.
- O perfil cita a "revisão 790f057" (divergência D5).

## 6. Whisper (configuração efetiva) [F]

Confirmada pela linha de configuração que a API registra na subida (2026-12-17 23:34:52 UTC, a subida em vigor; o PID 2934072 é o mesmo do `nvidia-smi`):

```
"whisper": "large-v3, cuda (GPUGPU-6ce94312-98a9-6091-6f22-a379d666ab14), int8_float16"
```

- **Modelo:** `large-v3`, conversão `Systran/faster-whisper-large-v3`, revisão `edaa852ec7e145841d8ffdb056a99866b5f0a478` no cache.
- **Dispositivo:** CUDA na 5090, por UUID. O "GPUGPU-" duplicado é só cosmético: o formato do log junta o prefixo "GPU" ao UUID (`config.py:296`).
- **Precisão:** `int8_float16`.
- **Outros parâmetros:** `language=pt`, `beam_size=1`, `vad_filter=False` (o Silero corta antes), `condition_on_previous_text=False` e `initial_prompt` com o vocabulário do câmpus (`app/pipeline/stt.py:44-96`).
- **Memória:** processo da API com 2.402 MiB.

## 7. Painel orçamentário e o vLLM [F, com interpretação]

- **Repositório do painel** (`~/Projetos/projetoIFG-em-Dados/ifg-em-dados-proad`):
  - `backend/perguntas/cliente.py:1-3` diz que "o vLLM roda no Pegasus e, no protótipo, chega por um túnel SSH";
  - `backend/config/settings.py:186-191` tem o modelo padrão `RedHatAI/Qwen3.5-9B-FP8-dynamic`;
  - `docs/demonstracao.md:255` diz que "a caixa depende do túnel SSH para o vLLM do Pegasus";
  - um teste reproduz o formato de chamada de ferramenta do Qwen3.5 (`tests/test_perguntas.py:188-190`, "teste de 16/12/2026").
- **No servidor:**
  - nenhuma unidade do painel no `systemd --user`. A busca por outras referências à porta foi o desvio DV2, e o resultado dela **não é usado** como evidência;
  - as únicas conexões abertas para o vLLM são da API do Pegasus (PID 2934072, `ss -tnp`);
  - nos últimos 3 dias, o log do vLLM registra 793 `POST /v1/chat/completions`, 17.264 `POST /v1/completions` (aquecimento), 34.528 `POST /tokenize` (aquecimento) e 50.081 `GET /v1/models`;
  - **[H]** os 4 pedidos com 200 a 500 tokens gerados no histograma (o Pegasus limita a 150) podem ser do teste do painel de 16/12. Isso não foi confirmado.
- **Conclusão:** a integração está **em desenvolvimento, como protótipo de demonstração**, ligada ao vLLM do Pegasus por um túnel SSH aberto sob demanda. Não é um serviço permanente. Mesmo assim, ela depende:
  - da disponibilidade do vLLM durante as demonstrações;
  - do **nome do modelo** (o padrão está fixo no código e muda por variável de ambiente);
  - do **formato das chamadas de ferramenta** do parser `qwen3_coder`.

  Trocar o modelo exige avisar o responsável pelo painel e ajustar o `LLM_MODELO` dele. A confirmação de que não há outro uso em produção fica com o coordenador.

## 8. Comportamento em produção

### 8.1 Métricas do vLLM desde a última subida (2026-12-16 10:59 UTC) [M]

- `prompt_tokens_total` 18.482.189; `generation_tokens_total` 183.808.
- `request_success_total`: `stop` 4.909, `length` 24.688, `abort` 0, `error` 0; `num_preemptions_total` 0.
- `prefix_cache_hits/queries` = 16.961.920 / 18.486.592 = 91,8%.
- **[I]** A taxa agrega os aquecimentos e não representa os turnos reais.
  - O histograma de tokens gerados tem 25.540 pedidos com 1 token, compatíveis com os aquecimentos (`max_tokens=1`), contra cerca de 4.177 com mais de 1 token. Estes são os pedidos reais de resposta, emoção, extração e, possivelmente, do painel.
  - Os aquecimentos são cerca de 86% dos pedidos e quase todos os tokens de entrada.
  - **A taxa de acerto dos pedidos reais não pode ser extraída das métricas agregadas.**

### 8.2 Distribuição de tokens por pedido (histogramas do vLLM) [M, com estimativa]

| Métrica | Fonte | Resultado |
| --- | --- | --- |
| Tokens gerados, pedidos reais (≈ 4.177, os com mais de 1 token) | `request_generation_tokens_bucket` menos o balde de 1 token | P50 entre 20 e 50; P90 e P95 entre 50 e 100; P99 entre 100 e 200 (cumulativo: ≤ 20: 12%; ≤ 50: 90%; ≤ 100: 97%; ≤ 200: 99,9%) [E: resolução limitada pelos baldes] |
| Tokens de entrada | `request_prompt_tokens_bucket` | **não separável**: os aquecimentos (prefixos fixos de ~700 tokens) caem nos mesmos baldes dos pedidos reais (≤ 100: 6.385; 500–1.000: 14.723; 1.000–2.000: 7.437; 2.000–5.000: 308; > 5.000: 0) |

O dimensionamento do KV pelos turnos reais (E2, seção 9) exige registrar os tokens **por pedido**, com `usage`, na instrumentação proposta no E2, seção 7.

### 8.3 Turnos registrados (`turnos.jsonl*`) [M]

- 1.657 turnos reais e 485 de teste, de 2026-11-12 a 2026-12-17.
- **Correção da revisão 1.** A contagem "1.002 com LLM sem ferramenta, 326 com ferramenta, 329 determinísticos" **não é válida**. Ela foi deduzida da presença de `ms.llm_primeiro_token`, mas esse campo também aparece em turnos respondidos por regra (por exemplo, nos de `regra: "transparencia"`, com os mesmos valores dos outros campos). **O caminho executado não pode ser reconstruído dos registros atuais**, e por isso o E2 propõe instrumentá-lo.
- Desde 2026-12-16, com o 9B e a visão, em 220 turnos reais:
  - `fala_ate_primeiro_audio` (`app/sessao.py:713-715`) com mediana de ~720 ms e p95 de ~800 ms na maioria dos turnos;
  - nos turnos com visão, `fala_ate_resposta` com mediana de 3,4 s e p95 de 4,0 s (n = 20);
  - nos turnos sem nenhum campo de LLM (n = 21), p95 de 1,05 s, puxado por um STT de 791 ms.

### 8.4 VAD: os 320 ms registrados e os 750 ms configurados [F]

**A inconsistência está resolvida pela leitura do código do Pegasus.** Não são a mesma grandeza.

- `vad_silencio_ms = 750` (log de configuração; `config.py:229`) é o silêncio que **encerra** a fala: o VAD só confirma o fim depois de 750 ms abaixo do limiar (`app/pipeline/vad.py:64,71`).
- `vad_previa_ms = 300` (log de configuração; `config.py:230`) é a **prévia**. Com 300 ms de silêncio, a sessão já **começa o turno de forma especulativa**: transcrição, regras, LLM e voz rodam, mas o envio fica preso num portão (`_Portao`, `app/sessao.py:58-81,240-255`). O portão só abre quando o VAD confirma o fim (750 ms). Se a pessoa volta a falar antes, o turno é cancelado.
- `ms.vad` é o silêncio **no instante em que o turno especulativo começou** (`turno.vad_s = vad.silencio_s`, `sessao.py:252`). Ele vale 320 ms porque o silêncio é contado em blocos de 20 ms (`vad.py:13`), e a primeira verificação que encontra ≥ 300 ms cai no bloco de 320 ms [I]. **Não é a espera do VAD.**
- Os tempos `ms.*` contam a partir do início do turno especulativo (`turno.py:84-88`):
  - `primeiro_audio`: áudio pronto, antes do portão (`turno.py:325`);
  - `primeiro_envio`: envio ao tablet, depois do portão (`sessao.py:692`).
- **Consequência:** `fala_ate_primeiro_audio = vad + primeiro_envio` é o tempo desde o início do silêncio final até o 1º envio. Ele inclui a espera até a confirmação do VAD.

**Medição nos 220 turnos reais desde 2026-12-16 [M]:**
- `primeiro_audio` (processamento): p50 151 ms, p90 311 ms, p95 512 ms, máximo 1.039 ms;
- `primeiro_envio`: p50 406 ms, p95 551 ms;
- em **197 de 220 turnos (90%)** o envio **esperou o portão** (diferença > 20 ms entre o áudio pronto e o envio). Ou seja, o processamento terminou antes da confirmação do VAD.

**Implicação para o protocolo [I]:** na maioria dos turnos, a latência percebida é dominada pela confirmação do VAD (~750 ms de silêncio), um parâmetro de configuração independente do modelo. Diferenças entre modelos só aparecem na latência percebida quando o processamento passa de ~430 ms (750 − 320). Por isso o E2 separa as três grandezas da seção 8.5 e usa a **latência de processamento** como métrica comparativa, medindo a percebida diretamente, sem somar percentis.

### 8.5 Três latências distintas

| Grandeza | Definição | Medida hoje |
| --- | --- | --- |
| **Espera do detector de fala** | do fim real da fala até a confirmação do VAD (≈ `vad_silencio_ms`, mais a histerese e a granularidade de 20 ms) | não registrada diretamente; precisa da marca `t_confirmacao` (instrumentação, E2, §7) |
| **Latência de processamento** | do início do turno especulativo (prévia) até o 1º áudio pronto (`ms.primeiro_audio`) e até o 1º áudio informativo pronto (`ms.resposta_primeiro_audio`) | sim |
| **Latência percebida** | do fim real da fala até o 1º áudio **enviado** (`vad + primeiro_envio`) e, nos finalistas, até o 1º áudio **reproduzido** no tablet (log do app) | parcial: o envio sim; a reprodução só com o tablet |

O "fim real da fala" é aproximado pelo `DetectorFala.fim` (início do silêncio final abaixo do limiar com histerese), o que o declara como aproximação. O p95 de ponta a ponta é **medido diretamente** em cada turno, nunca obtido somando percentis de componentes.

- **Limitação:** os arquivos misturam o 27B (novembro) e o 9B, e os turnos antigos não têm o campo `regra`. Servem como ordem de grandeza, não como linha de base.

## 9. Limitações dos scripts de avaliação existentes [F, com interpretação]

| Script | O que faz | Limitação para esta seleção |
| --- | --- | --- |
| `scripts/avaliar.py` | ~19 categorias × 20 perguntas pelo `turno.falar` real, em texto ou com `--voz` (Piper → Whisper) | (1) As regras determinísticas respondem boa parte dos casos e o caminho executado não é registrado. (2) A latência vai do fim da transcrição ao primeiro áudio pronto: sem VAD, sem Whisper (no modo texto) e sem a rede. (3) A voz é sintética. (4) Sem repetição, intervalo de confiança ou ordem alternada. (5) O acerto é por palavras-chave |
| `scripts/comparar_modelos.py` | 30 perguntas fixas, de ponta a ponta pelo WebSocket | (1) São 5 por grupo: amostra pequena. (2) Exige trocar o perfil de produção. (3) A qualidade é conferida à mão, sem protocolo cego |
| `scripts/carga.py` | N tablets simulados com WAVs reais em tempo real | É a base certa para a concorrência de sessões completas. Não lê o `/metrics` nem a energia, e esbarra no `max_sessoes` (4 em produção) |
| `scripts/medir_ferramentas.py` | Mede ferramentas e latência | Não valida o schema nem separa o erro do modelo do erro do parser |
| Todos | — | Não há bateria direta na API do modelo, nem de visão com imagens fixas, nem de injeção indireta, nem registro de energia ou de tokens por pedido |

O servidor corta toda resposta em `frases_max` frases (`app/pipeline/turno.py:338,383`). A aderência ao limite de 2 frases só se mede na avaliação isolada. Também mudam a resposta antes do usuário: a trava de emoção (`regras.emocao_do_llm`) e o filtro de saída.

## 10. Divergências entre a documentação e a implementação, com as correções propostas

As correções serão aplicadas num commit documental à parte, **fora deste branch**, depois de autorizadas. A `main` não é alterada nesta etapa.

| # | Documento | Diz | Realidade (fonte) | Correção proposta |
| --- | --- | --- | --- | --- |
| D1 | `CLAUDE.md`, "Implantação", cache de prefixo | bloco de 832 tokens | bloco de **576** tokens no 9B com visão; "Mamba cache mode align" ligado por padrão (log; `/metrics`) | "bloco de 576 tokens no 9B (832 no 27B)", citando a origem no log |
| D2 | `CLAUDE.md`, tabela "Servidor" e parágrafo "RTX 5090" | LLM = Qwen3.8 27B; "~26 GB da GPU1" | 9B FP8, 15.196 MiB (perfil `llm.env → qwen3.5-9b.env`) | tabela com o 9B em uso e o 27B como alternativa; tirar "GPU1" (é a 5090 pelo UUID) |
| D3 | `CLAUDE.md`, "Ferramentas (emoção)" | XML do "template do Qwen3.8" | o template do Qwen3.5 também usa `<function=…>` (`chat_template.jinja`) | "o template do Qwen3.5/3.8" |
| D4 | `servidor/scripts/pegasus-ligar:9` | reserva para o "Whisper large-v3-turbo float16 (2592 MiB)" | large-v3 int8_float16, 2.402 MiB (nvidia-smi) | atualizar o comentário; manter a reserva de 2.600 MiB |
| D5 | `servidor/llm/qwen3.5-9b.env:1` | "revisão 790f057" | revisão carregada `b7b02b9` (seção 5) | corrigir o comentário e fixar `--revision` no perfil (mudança funcional, para depois) |
| D6 | `servidor/app/config.py:207-210` | padrões `large-v3-turbo`/`float16` | produção `large-v3`/`int8_float16` pelo ambiente (log) | alinhar os padrões à produção ou registrar no `CLAUDE.md` que o ambiente sobrescreve |
| D7 | `CLAUDE.md` e `servidor/llm/qwen3.5-9b.env` | dimensionamento para conviver com o Ollama do SciTech | determinação de 2026-12-20: exclusividade (seção 3) | registrar a regra de exclusividade e marcar a convivência como histórica |
| D8 | `CLAUDE.md` | o vLLM serve só o Pegasus | o painel o usa como protótipo, por túnel (seção 7) | registrar a dependência e o aviso antes de trocar ou reiniciar o modelo |
| D9 | E2, revisão 1, seção 3 | `PEGASUS_TOKENS` | a autenticação é por tablet, em `PEGASUS_TABLETS` (`config.py:84-85,246`; `seguranca.py:17-29`); `PEGASUS_TOKENS` é ignorado com aviso (`main.py:71-72`) | corrigido no E2, revisão 2 |
| D10 | E0, revisão 1, seção 6.2 | contagem por caminho | inválida (seção 8.3) | corrigida nesta revisão |

## 11. Testes automatizados [F]

`../.venv/bin/python -m pytest -q -p no:cacheprovider` no servidor, commit `05558ce`: **1.590 aprovados em 90,4 s**, sem falhas. São testes de unidade e integração com o LLM simulado; não medem a qualidade do modelo.

## 12. Riscos e condicionantes para as próximas etapas [I]

1. **Exclusividade:** o Pegasus não garante exclusão bilateral (seção 3.2). Antes de cada janela, a verificação da camada 1 (só `systemctl is-active` e `nvidia-smi`) é obrigatória. Com o SciTech em execução, a janela é abortada e o coordenador é avisado, sem nenhuma ação sobre o SciTech.
2. **Uma GPU, um vLLM:** a GPU não comporta dois vLLMs grandes. As janelas experimentais desligam a produção, inclusive para as demonstrações do painel (seção 7).
3. **Disco raiz:** o `/` tem 13 GiB livres e já recebe caches (Hugging Face, uv, vLLM). Os experimentos devem apontar `HF_HOME`, `VLLM_CACHE_ROOT`, `TRITON_CACHE_DIR`, `XDG_CACHE_HOME`, `UV_CACHE_DIR` e `TMPDIR` para `/data`.
4. **Versões do vLLM:** candidatos que exigem um vLLM mais novo pedem um venv separado (Q4).
5. **Revisão sem fixação:** a produção não fixa `--revision`, e o `refs/main` do cache já mudou uma vez. Todo experimento fixa a revisão (E1, seção 2).
