# E1 — Inventário técnico dos modelos

- **Revisão 3** (2026-12-20): corrige as conversões de unidades na análise do Qwen4 (P2.6) e confirma o Qwen4 e o Nemotron como exploratórios, sem instalação nesta campanha (P2.7).
- **Revisões anteriores:** 2 (commit `516a7ba`; itens E1.1 a E1.4 do primeiro parecer) e 1 (commit `fb05fd0`).
- **Data das consultas:** 2026-12-20. Todos os ids, revisões e issues foram reconferidos nesta revisão:
  - Hugging Face: `/api/models/<id>` (campo `sha`), `/api/models/<id>/commits/main`, `config.json`, `chat_template.jinja`, `README.md`;
  - GitHub: `gh api repos/vllm-project/vllm/issues/<n>`;
  - vLLM Recipes.
- **Nenhum peso foi baixado e nenhum checkpoint foi carregado.** Toda compatibilidade abaixo é documental até o E3.

**Legenda:** **[F]** verificado em fonte primária; **[E]** estimativa; **[NV]** não verificado; **[H]** hipótese.

**Unidades:** os tamanhos de checkpoint são em GB decimal (soma dos `.safetensors` informada pela API do HF); a memória da GPU é em MiB ou GiB. A VRAM de pesos ≈ tamanho em disco é uma estimativa grosseira [E], sem KV, estado GDN, CUDA graphs, Whisper (2.402 MiB, medido) e margem.

## 1. Premissas do pedido conferidas

| Premissa | Situação |
| --- | --- |
| Qwen3.5 9B NVFP4 existe | Sim: `RedHatAI/Qwen3.5-9B-NVFP4` [F] (seção 3) |
| Qwen3.6 35B-A3B NVFP4 | Sim: `nvidia/…-NVFP4` (ModelOpt; `pipeline_tag` text-generation, visão [NV]) e `RedHatAI/…-NVFP4` (image-text-to-text) [F] |
| Qwen4 35B-A3B | Existe. Candidato **exploratório condicionado** (seção 4) |
| "Gemma 4 12B Unified" | É o `google/gemma-4-12B-it` (arquitetura `Gemma4UnifiedForConditionalGeneration`) [F] |
| Ministral 3 8B/14B Instruct | Ids com o sufixo `-2512`. O Instruct oficial já é FP8 [F] |
| Exclusividade Pegasus × SciTech | Requisito definitivo (E0, seção 3). As estimativas de "cabe" abaixo consideram a 5090 inteira: 31,84 GiB menos o Whisper e a margem |
| vLLM 0.33 é o mais recente | Não: 0.34.0 (2026-11-16) e 0.35.0 (2026-12-08) [F] |

## 2. Revisões exatas dos checkpoints (HEAD de `main` em 2026-12-20) [F]

Todo experimento fixa `--revision <sha>`, nunca `main`.

| Checkpoint | Revisão (`sha`) | Última modificação | `pipeline_tag` | Arquitetura (`config.json`) | Base declarada |
| --- | --- | --- | --- | --- | --- |
| `RedHatAI/Qwen3.5-9B-FP8-dynamic` | `b7b02b9b0e128b5961be3226ce85d71cd52a94a7` (**a carregada em produção**, E0, seção 5) | 2026-12-02 | image-text-to-text | `Qwen3_5ForConditionalGeneration` | `Qwen/Qwen3.5-9B` |
| `RedHatAI/Qwen3.5-9B-NVFP4` | `b75c54aad557742100efb3c1044ea79e65d48c65` | 2026-12-02 | image-text-to-text | idem | `Qwen/Qwen3.5-9B` |
| `Qwen/Qwen3.5-9B` (base) | `c202236235762e1c871ad0ccb60c8ee5ba337b9a` | 2026-03-02 | image-text-to-text | idem | `Qwen/Qwen3.5-9B-Base` |
| `cyankiwi/Qwen3.8-27B-AWQ-INT4` | `e3a700906e6a73ba4290b1873dc2ba8198527ab5` | 2026-10-19 | image-text-to-text | idem | `Qwen/Qwen3.8-27B` |
| `nvidia/Qwen3.6-35B-A3B-NVFP4` | `1355db6a052410cfd62085d94b58866fd0f2c3c5` | 2026-08-29 | text-generation | `Qwen3_5MoeForConditionalGeneration` | `Qwen/Qwen3.6-35B-A3B` |
| `RedHatAI/Qwen3.6-35B-A3B-NVFP4` | `9b478f8aa61ef26aadb72a337403eacbc545649b` | 2026-12-02 | image-text-to-text | idem | idem |
| `QuantTrio/Qwen3.6-35B-A3B-AWQ` | `119886a1072372348f73ef0df2d801cdcc0f455b` | 2026-04-17 | image-text-to-text | idem | idem |
| `maritaca-ai/S5-nano-FP8` | `70ca6db87c62bd0f7d202464a6ab5dd2814cb9fb` | 2026-11-16 | image-text-to-text | `Qwen3_5ForConditionalGeneration` | `maritaca-ai/S5-nano` |
| `maritaca-ai/S5-nano` (BF16) | `fe3a3581c33cb22917770ef1987b7c6e30929425` | 2026-11-10 | image-text-to-text | idem | não declarada (o card diz: Qwen3.5-4B com pré-treino continuado) |
| `RedHatAI/gemma-4-26B-A4B-it-NVFP4` | `3915921bd348e2f4007df67d52eda3fc942f4bc9` | 2026-12-02 | image-text-to-text | `Gemma4ForConditionalGeneration` | `google/gemma-4-26B-A4B-it` |
| `cyankiwi/gemma-4-26B-A4B-it-AWQ-4bit` | `5c5db8a7aeabb70b27923ef56536aa5343ecbb5b` | 2026-10-19 | image-text-to-text | idem | idem |
| `RedHatAI/gemma-4-12B-it-NVFP4` | `604bb740f0d94a5eb8e92331c1ed7cdf643c919c` | 2026-12-02 | any-to-any | `Gemma4UnifiedForConditionalGeneration` | `google/gemma-4-12B-it` |
| `RedHatAI/gemma-4-12B-it-FP8-Dynamic` | `a3fdc0c8a16af580713bffd7da5905038fe3a3c6` | 2026-12-02 | any-to-any | idem | idem |
| `google/gemma-4-E4B-it-qat-w4a16-ct` | `6cd26aaa2357fb2bad8c51699a7558a4d1a965bb` | 2026-07-20 | any-to-any | `Gemma4ForConditionalGeneration` | `…-qat-q4_0-unquantized` |
| `google/gemma-4-31B-it-qat-w4a16-ct` | `52f3f65bc7a02d555763bc923bd1d9094898219d` | 2026-07-20 | image-text-to-text | idem | idem |
| `mistralai/Ministral-3-8B-Instruct-2512` | `d2ff65a33fc5f72d77a65a2bc366feefd44ca320` | 2026-11-24 | — | `Mistral3ForConditionalGeneration` | `…-8B-Base-2512` |
| `mistralai/Ministral-3-14B-Instruct-2512` | `d5c22c88d8d86ab6a1eb7a0a804720a111810dee` | 2026-11-24 | — | idem | `…-14B-Base-2512` |
| `Qwen/Qwen4-35B-A3B` (exploratório) | `c93e56b88723044caa5fb44d752795e41f7a0cc8` | 2026-12-08 | image-text-to-text | `Qwen4MoeForConditionalGeneration` | — |
| `nvidia/Qwen4-35B-A3B-NVFP4` (exploratório) | `00b1f612ea8c24739c2fc38d010d92ce54349e22` | 2026-12-17 | text-generation | idem | `Qwen/Qwen4-35B-A3B` |
| `nvidia/NVIDIA-Nemotron-3.5-Bolt-74B-A9B-24GB` (exploratório) | `e0590ed2f3a564fd99725d9d891cb09deb7cc201` | 2026-11-07 | image-text-to-text | `NemotronH_Omni_Reasoning_V3` | `…-BF16` |

O `RadixArk/Qwen4-35B-A3B-NVFP4`, citado na seção 4, não foi reconferido nesta revisão [NV].

## 3. Candidatos da campanha (lista revisada pelo parecer)

### 3.1 Primeira rodada

| Modelo / checkpoint | Licença | Arquitetura | Parâmetros totais / ativos | Modalidades | pt | Parser (vLLM) | Thinking (como desligar) | Quantização | Disco | Cabe na 5090 com o Whisper? [E] | vLLM 0.33 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| **Qwen3.5 9B FP8** (B0/B1) | Apache-2.0 | denso híbrido (3 GDN : 1 atenção), 32 camadas | 9B / 9B | texto, imagem, vídeo | "201 línguas"; pt não citado | `qwen3_coder` | `enable_thinking: false` | FP8 W8A8 dinâmico por tensor (llm-compressor); visão em bf16; MTP no checkpoint | 14,01 GB | sim (medido: 15.196 MiB a 0,45) | sim (em uso) |
| **Qwen3.5 9B NVFP4** | Apache-2.0 | idem | idem | idem | idem | `qwen3_coder` | idem | NVFP4 (GPTQ com observador "nvfp4_expanded_imatrix", versão 1.1 de 2026-11-06); visão **e MTP em BF16** | 9,36 GB | sim | provável; riscos de NVFP4 no sm_120 (seção 5) |
| **Qwen3.8 27B AWQ** | Apache-2.0 | denso híbrido, 64 camadas | 27B / 27B | texto, imagem | não declarado | `qwen3_coder` | `enable_thinking: false` | AWQ INT4 (compressed-tensors) | 21,02 GB | sim (perfil 0,85, já usado) | sim |
| **Qwen3.6 35B-A3B** NVFP4 (`nvidia` ou `RedHatAI`) ou AWQ (`QuantTrio`) | Apache-2.0 | MoE híbrido, 256 especialistas, 40 camadas | 35B / 3B (**todos os 35B ficam na VRAM**) | texto, imagem, vídeo (visão NV no NVFP4 da NVIDIA) | não declarado | `qwen3_coder` | `enable_thinking: false` | NVFP4 de 23,42 GB (`nvidia`) ou 25,04 GB (`RedHatAI`, "preliminary"); AWQ de 25,46 GB | 23–26 GB | apertado: ~5 GiB para KV, grafos e margem | classe presente; bugs abertos do MoE NVFP4 no sm_120 (#67914) |
| **S5-nano FP8** | Apache-2.0 (arquivo `LICENSE` no repositório) | denso híbrido (`Qwen3_5ForConditionalGeneration`), 4,66B | 4,66B | **texto e imagem**: `config.json` com `vision_config`, template com imagem, projetor de visão nos GGUF (`mmproj-S5-nano-F16.gguf`) e o card cita `--language-model-only` para excluir o codificador de visão | **PT-BR nativo** (pré-treino continuado) | `qwen3_coder` (comando do card) | `enable_thinking: false` (o padrão é `true`) | FP8 E4M3 por canal de saída, ativações dinâmicas por token; embeddings, visão e MTP em BF16 | 5,8 GB | sim, folgado | provável (mesma classe do 9B) |

**S5-nano: o que foi verificado e o que falta (resposta ao item E1.1):**
- **Visão:** **[F] documental.** O checkpoint inclui o codificador de visão, e o modelo é multimodal no formato. A **qualidade** da visão não tem número publicado no card [NV], e a avaliação será experimental (I5). Até lá, ele é candidato **multimodal no formato, com qualidade visual não demonstrada**. Se falhar na I5, passa a candidato textual e não substitui o modelo atual por inteiro.
- **Tool calling:** o card afirma "strong performance in function calling, tool use, and structured outputs" e publica tabelas de benchmarks do fabricante. As células "Tool calling not supported" dessas tabelas se referem a **outros modelos comparados**, não ao S5-nano [F]. Não há medição própria: será verificado na I3.
- **Saídas estruturadas:** o card publica o "Structured Output Benchmark · Weighted JSON pass rate" (do fabricante). No vLLM, a saída estruturada depende do backend de gramática, e será testada com o JSON restrito de `llm.extrair_respostas`.
- **Licença:** Apache-2.0 [F].
- **vLLM:** mesma classe do 9B em produção, presente no 0.33 [F]. O card não traz uma versão mínima, então o carregamento fica para o E3.

### 3.2 Comparação FP8 × NVFP4 do 9B (premissa da hipótese H1) [F]

| Aspecto | FP8 (`b7b02b9`) | NVFP4 (`b75c54a`) |
| --- | --- | --- |
| Base declarada | `Qwen/Qwen3.5-9B` | `Qwen/Qwen3.5-9B` |
| **Revisão da base usada na quantização** | não declarada | não declarada |
| Método | FP8 dinâmico por tensor (W8A8) | GPTQ NVFP4 (W4A4) com "nvfp4_expanded_imatrix" |
| Não quantizados | visão e embeddings | visão e **MTP em BF16** |
| MTP | `model_mtp.safetensors` presente | presente, com a receita de `--speculative-config` no card |
| Tokenizador e processador | sincronizados com a base em 2026-12-02 | sincronizados com a base em 2026-12-02 |

**Consequência:** a comparação mede **duas configurações completas de quantização** (método, calibração e camadas preservadas diferentes), não só "a precisão numérica". Não é possível afirmar que as duas partem da mesma revisão da base. Uma pergunta à RedHat, ou a leitura do `recipe.yaml` de cada uma, pode esclarecer [NV]. O E2 trata isso como uma ameaça à validade.

### 3.3 Segunda rodada

| Modelo / checkpoint | Licença | Arquitetura | Parâmetros totais / ativos | Modalidades | pt | Parser (vLLM) | Thinking | Quantização | Disco | vLLM 0.33 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Gemma 4 26B-A4B (`RedHatAI/…-NVFP4` ou `cyankiwi/…-AWQ-4bit`) | Apache-2.0 | MoE (128 especialistas, 8+1 ativos), atenção local/global | 25,2B / 3,8B | texto, imagem | 140+ línguas no pré-treino; pt não listado | `gemma4` (+ `--reasoning-parser gemma4`) | `enable_thinking` false por padrão, mas emite um canal vazio | NVFP4 W4A4 de 16,42 GB; AWQ de 17,19 GB | 16–17 GB | classe presente (≥ 0.19) |
| Ministral 3 8B (`mistralai/…-8B-Instruct-2512`) | Apache-2.0 | denso, LM de 8,4B + visão de 0,4B | ~8,9B | texto, imagem | **pt listado** | `mistral` (+ formatos mistral) | não tem | FP8 oficial | 10,42 GB | sim (≥ 0.12) |
| Ministral 3 14B (`mistralai/…-14B-Instruct-2512`) | Apache-2.0 | denso, LM de 13,5B + visão de 0,4B | ~13,9B | texto, imagem | **pt listado** | `mistral` | não tem | FP8 oficial | 15,73 GB | sim; usar o formato mistral (#66113, #71342) |
| Gemma 4 12B Unified (`RedHatAI/…-NVFP4` ou `-FP8-Dynamic`) | Apache-2.0 | denso sem codificador separado, 48 camadas | 11,95B | texto, imagem, áudio (≤ 30 s) | idem Gemma | `gemma4` | idem | NVFP4 de 10,26 GB; FP8 de 15,04 GB ("preliminary") | 10–15 GB | classe presente (≥ 0.23) |
| Gemma 4 E4B (opcional; `google/…-qat-w4a16-ct`) | Apache-2.0 | denso com PLE | 4,5B efetivos (8B com embeddings) | texto, imagem, áudio | idem | `gemma4` | sem canal vazio | QAT W4A16 oficial | 11,51 GB | sim |
| Gemma 4 31B (opcional; `google/…-31B-it-qat-w4a16-ct`) | Apache-2.0 | denso, 30,7B | 30,7B | texto, imagem | idem | `gemma4` | idem | QAT W4A16 | 23,3 GB | sim; memória apertada (~4–5 GiB livres [E]) |

**Fora da campanha (decisão do parecer):** Inkling 2 Mini (exige vLLM 0.35; o raciocínio não desliga totalmente; o card avisa de menor confiabilidade com ferramentas) e LFM2.5-24B-A2B (sem visão; licença com restrição comercial).

**Saídas estruturadas:** no vLLM elas dependem do backend de gramática, não do modelo; serão verificadas em todos no E3. **Português:** nenhum card traz uma medida para pt-BR feita por nós. Os benchmarks dos cards são de terceiros e **não serão usados** como resultado.

## 4. Candidatos exploratórios futuros (sem instalação nesta campanha)

### 4.1 Qwen4 35B-A3B

A exigência de um "checkpoint de até 25 GB" da revisão 1 foi **retirada**. A investigação documental considera separadamente:

| Aspecto | Evidência (fonte; data de consulta 2026-12-20) |
| --- | --- |
| Composição | 35B (3B ativos) + **20B de embeddings n-gram** (10 milhões de bigramas e trigramas, na camada 2) + 2B de MTP (card oficial) [F] |
| Pesos residentes na VRAM | 39,7 GB em FP8 e 72,7 GB em BF16 (receita do vLLM). NVFP4 com especialistas em 4 bits: o PR **#72244** (aberto), numa RTX 5090 com o `RadixArk/Qwen4-35B-A3B-NVFP4`, mediu pico de **31.924 MiB (31,18 GiB) de 32.607 MiB (31,84 GiB)**, incluindo KV fixado em 3,63 GiB, imagens de 4096×4096 e 16 pedidos. O PR **#71847** (aberto), com 32K de contexto, mediu pico de 29.636 a 30.044 MiB (28,94 a 29,34 GiB) [F, medições de terceiros]. Os valores da receita (39,7 GB, 72,7 GB) são em GB decimal |
| Embeddings na RAM (offload) | "N-gram table … offloaded to host RAM by default": 20,5 GB em FP8 ou 41 GB em BF16 (receita). No #72244, o `docker stats` mostrou **43 a 53 GiB** de RAM do host. O servidor tem 125 GiB (111 GiB disponíveis) [F] |
| Offload seletivo | É o padrão da receita para a tabela n-gram. O efeito na latência por token não foi isolado por terceiros [NV] |
| Latência (terceiros) | #71847: TTFT de ~2,45 s num prompt de 32.704 tokens frio, e de 139 ms com o prefixo em cache. #72244: decodificação de 211 tok/s em prosa e 290 tok/s em código, num stream, com o thinking desligado. Isso não substitui a medição local [F, terceiros] |
| Runtime | Nenhum vLLM lançado. `Qwen4MoeForConditionalGeneration` entrou no `main` pelo PR **#71659** (merge em 2026-12-04) e não está nas tags v0.33.0 nem v0.35.0. Exige a imagem `vllm/vllm-openai:qwen4` ou um wheel nightly (o #72244 usou `0.35.0rc1.dev499`). Os comandos dos PRs usam **Docker** (o #71847 inclui `--privileged`) [F] |
| Código remoto | tokenizador e processador próprios (`tokenization_qwen4.py`) e `--trust-remote-code`: **risco de executar código do repositório** [F] |
| Estabilidade | #72239 (b12x quebra na subida com NVFP4 e MTP, no sm_120); #73914 e #72437 (saídas estruturadas no Qwen4, abertos) [F] |
| Compatibilidade com o Pegasus | No pico do #72244 (31.924 MiB = 31,18 GiB, numa GPU de 32.607 MiB = 31,84 GiB), sobram **683 MiB**, menos que o Whisper sozinho (2.402 MiB) [cálculo sobre medição de terceiros]. Na configuração de 32K do #71847 (pico de 29.636 a 30.044 MiB = 28,94 a 29,34 GiB), sobram 2.563 a 2.971 MiB (2,50 a 2,90 GiB), menos que o Whisper mais a margem de 768 MiB (3.170 MiB = 3,10 GiB) [E]. Seria preciso reduzir o KV ou o contexto, ou tirar o Whisper da GPU (o que mudaria um requisito: estabilidade do Whisper, E2, §9) |
| Parser | `--tool-call-parser qwen4 --reasoning-parser qwen4` (blog do Qwen4) [F] |

**Proposta:** manter o Qwen4 como exploratório. A reconsideração depende de: (a) um vLLM **lançado** com suporte; (b) um teste de memória com Whisper e KV dimensionados pelos turnos reais (E2, seção 9); (c) parecer sobre o `trust-remote-code` e sobre o uso de Docker no servidor compartilhado.

### 4.2 Nemotron 3.5 Bolt 74B-A9B-24GB

| Aspecto | Evidência [F, card de 2026-11-07, revisão `e0590ed`] |
| --- | --- |
| Licença | **OpenMDW-1.1** (`license: other`). Os termos ainda não foram analisados juridicamente para o IFG [NV] |
| Quantização | "IQ2 (2-bit quantization with quantization-aware training)", em 24 GB. O efeito da quantização agressiva em PT-BR e com ferramentas não tem medição independente [NV] |
| Runtime | imagem `vllm/vllm-openai:nightly-77154ca6…`, `vllm download-kernels`, `VLLM_USE_V2_MODEL_RUNNER=1` |
| Plugins externos | baixa `ultra_v3_reasoning_parser.py` do repositório e usa `--reasoning-parser-plugin`, além de `--trust-remote-code`: **código externo executado no servidor** |
| Speculative decoding | drafter "LiLiCorr" via DFlash, com 7 tokens |
| Hardware | o card cita Ampere (A100), Hopper (H100-80GB) e Blackwell |

**Proposta:** exploratório. Exige parecer sobre a licença, auditoria dos arquivos `.py` externos e um venv ou contêiner isolado.

## 5. Estado do vLLM [F]

- **Versões:** 0.33.0 (2026-11-02, instalada), 0.34.0 (2026-11-16) e 0.35.0 (2026-12-08).
- **0.34:** `gpu_memory_utilization` padrão = 1,0 com KV extensível; `--block-size` padrão 64; `--mamba-cache-mode` sem efeito. O PR #63830 (merge em 2026-11-20) remove o `mamba_cache_mode`.
- **0.35:** o PR #68934 (merge em 2026-11-24) faz um `--prefix-match-unit` explícito falhar na subida se os acertos caírem para bloco inteiro. Isso afeta a configuração de produção, então **não atualizar a produção sem uma janela de testes**.
- **Cache de prefixo híbrido:** `--enable-mamba-shared-prefix-checkpoint` existe no 0.33 (hoje `False`).
- **MTP:** `Qwen3_5MTP` e `Qwen3_5MoeMTP` estão no registry do 0.33.

## 6. Issues e PRs citados (rastreabilidade)

Consulta de 2026-12-20, por `gh api repos/vllm-project/vllm/issues/<n>`. **Todas as 34 referências existem.** "Versões" e "hardware" vêm do corpo da issue; "—" quer dizer que a informação não consta no corpo. A URL de cada uma é `https://github.com/vllm-project/vllm/issues/<n>` (ou `/pull/<n>` nos PRs).

| # | Tipo | Estado | Aberta / fechada | Título (resumido) | Versões | Hardware | Relação com os candidatos | Contorno |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| [31085](https://github.com/vllm-project/vllm/issues/31085) | issue | fechada | 2025-12-20 / 2026-12-08 | suporte SM120 a kernels NVFP4 MoE nativos | 0.13.0 | RTX 5090, SM120 | MoE NVFP4 (Qwen3.6, Gemma 26B) | fechada como implementada |
| [38182](https://github.com/vllm-project/vllm/issues/38182) | issue | aberta | 2026-03-26 | MTP reduz o acerto do cache de prefixo (Qwen3.5-35B-A3B) | — | — | MTP no perfil B dos Qwen | medir o cache com e sem MTP |
| [39392](https://github.com/vllm-project/vllm/issues/39392) | issue | aberta | 2026-04-09 | parser `gemma4` produz `<pad>` sob pedidos concorrentes | — | — | Gemma 4 com ferramentas e mais de 1 sessão | o autor serializa os pedidos com uma trava global (perde vazão) |
| [39595](https://github.com/vllm-project/vllm/issues/39595) | issue | fechada | 2026-04-12 / 2026-12-09 | Gemma 4 26B NVFP4 falha com TP=2 | — | — | não se aplica (TP=1) | — |
| [40677](https://github.com/vllm-project/vllm/issues/40677) | issue | aberta | 2026-04-23 | Gemma 4 falha ao forçar o FLASHINFER no SM120 | — | RTX PRO 6000 (SM120) | Gemma 4 | não forçar o backend; usar o padrão |
| [45238](https://github.com/vllm-project/vllm/issues/45238) | issue | aberta | 2026-06-11 | cache de prefixo híbrido cai a 0% quando o checkpoint "align" cai nos tokens únicos | — | — | todos os Qwen3.x híbridos; explica o aquecimento | o aquecimento atual; `--enable-mamba-shared-prefix-checkpoint` (H4) |
| [47906](https://github.com/vllm-project/vllm/issues/47906) | issue | aberta | 2026-07-07 | parser `gemma4` devolve argumentos sem aspas como string | 0.23.0, 0.24.0 | — | Gemma 4 com `calcular` e `clima` | validar o schema no cliente |
| [48945](https://github.com/vllm-project/vllm/issues/48945) | issue | aberta | 2026-07-17 | Ministral quebra com `--kv-cache-dtype fp8` | 0.25.1 | — | Ministral, no perfil B | não usar KV fp8 no Ministral |
| [50889](https://github.com/vllm-project/vllm/issues/50889) | issue | aberta | 2026-08-03 | `finish_reason=tool_calls` com `tool_calls` vazio (sem streaming) | — | — | Gemma 4 | o Pegasus usa streaming; verificar no E3 |
| [53481](https://github.com/vllm-project/vllm/issues/53481) | issue | aberta | 2026-08-23 | FLASHINFER degenera o Mistral3 no sm_120 | 0.26.0 | SM120 | Ministral | não forçar o FLASHINFER |
| [62820](https://github.com/vllm-project/vllm/issues/62820) | issue | aberta | 2026-10-21 | o autotune do `fp4_gemm` muda tokens a temperatura 0 (Qwen3.8-27B NVFP4) | 0.32.0 | **RTX 5090**, SM120 | todo NVFP4 denso (9B NVFP4) | `--disable-flashinfer-autotune` (usado nas receitas dos PRs #71847 e #72244); verificar o determinismo no E3 |
| [63830](https://github.com/vllm-project/vllm/pull/63830) | PR | merge | 2026-10-26 / 2026-11-20 | remove o `mamba_cache_mode` | 0.34.0 | — | atualização futura do vLLM | — |
| [65139](https://github.com/vllm-project/vllm/issues/65139) | issue | aberta | 2026-11-02 | acesso ilegal de memória na atenção b12x, no 1º passo de verificação do MTP | 0.32.0, **0.33.0** | RTX PRO 6000 (SM120) | MTP com o backend b12x | não usar o b12x com MTP; testar o MTP só no perfil B, com o backend padrão |
| [66113](https://github.com/vllm-project/vllm/issues/66113) | issue | aberta | 2026-11-06 | Ministral-3 FP8 com `--config-format hf`: torre de visão e projetor errados | **0.33.0** | — | Ministral | `--config-format mistral --load-format mistral --tokenizer-mode mistral` |
| [66430](https://github.com/vllm-project/vllm/issues/66430) | issue | aberta | 2026-11-08 | template de ferramentas do Gemma 4 com `enable_thinking=false` | 0.20 (o reporter diz que é igual no main) | — | Gemma 4 na 2ª rodada de ferramentas | testar o template alternativo; registrar no E3 |
| [67914](https://github.com/vllm-project/vllm/issues/67914) | issue | aberta | 2026-11-16 | MoE NVFP4 `flashinfer_b12x` devolve lixo no SM120 | — | RTX PRO 6000 (SM120) | Qwen3.6 NVFP4, Gemma 26B NVFP4 | escolher outro backend de MoE (ex.: `marlin`, #72288); preferir o AWQ |
| [68934](https://github.com/vllm-project/vllm/pull/68934) | PR | merge | 2026-11-20 / 2026-11-24 | falha rápida quando o `prefix_match_unit` cai para bloco inteiro | 0.35 | — | configuração de produção, numa atualização | revisar o `--prefix-match-unit` antes de atualizar |
| [69021](https://github.com/vllm-project/vllm/pull/69021) | PR | merge | 2026-11-20 / 2026-11-21 | Inkling 2: caminho TMA no SM12x | — | SM12x | não se aplica (Inkling fora) | — |
| [69083](https://github.com/vllm-project/vllm/pull/69083) | PR | aberto | 2026-11-21 | receita: CUDA graphs no Qwen3.8-27B NVFP4 numa RTX 5090 | — | RTX 5090 | 27B, se houver NVFP4 no perfil B | — |
| [69168](https://github.com/vllm-project/vllm/pull/69168) | PR | merge | 2026-11-21 / 2026-11-22 | GEMM de M pequeno na 5090 (sm120), pelo Inkling2-Mini | 0.35 | RTX 5090 | indireto | — |
| [71342](https://github.com/vllm-project/vllm/issues/71342) | issue | aberta | 2026-12-02 | Pixtral pula o projetor com safetensors em formato HF | **0.33.0** | — | Ministral (BF16 em formato HF) | usar o formato mistral |
| [71394](https://github.com/vllm-project/vllm/issues/71394) | issue | aberta | 2026-12-02 | checkpoint w4a16 do `gemma4_unified` não carrega | 0.19.1 (anterior ao suporte ao Unified, 0.23) | — | Gemma 4 12B QAT | preferir os NVFP4/FP8 da RedHat; verificar no E3 |
| [71480](https://github.com/vllm-project/vllm/issues/71480) | issue (RFC) | aberta | 2026-12-03 | consolidar os backends de MoE no SM120 | 0.35.0rc1 | RTX 5090, RTX PRO 6000 | MoE na 5090 | matriz de benchmarks útil para escolher o backend |
| [71659](https://github.com/vllm-project/vllm/pull/71659) | PR | merge | 2026-12-03 / 2026-12-04 | adiciona o Qwen4 MoE | só no main | SM100, SM120 | Qwen4 (exploratório) | — |
| [71847](https://github.com/vllm-project/vllm/pull/71847) | PR | aberto | 2026-12-04 | receita: Qwen4-35B-A3B NVFP4 numa RTX 5090 | nightly | RTX 5090 | Qwen4 (seção 4.1) | — |
| [72239](https://github.com/vllm-project/vllm/issues/72239) | issue | aberta | 2026-12-06 | `--moe-backend b12x` quebra com NVFP4 e MTP não quantizado | — | RTX PRO 6000 (SM120) | Qwen4 e MoE NVFP4 com MTP | outro backend de MoE |
| [72244](https://github.com/vllm-project/vllm/pull/72244) | PR | aberto | 2026-12-06 | receita: Qwen4 numa RTX 5090 (NVFP4, 498K de contexto, ferramentas) | 0.35.0rc1.dev | RTX 5090 | Qwen4 (seção 4.1) | — |
| [72288](https://github.com/vllm-project/vllm/issues/72288) | issue (doc) | aberta | 2026-12-06 | NVFP4 no SM120: caminho só-pesos (Marlin) mais perto do BF16 | — | SM120 | todos os NVFP4 | `--linear-backend marlin --moe-backend marlin` (testar no E3) |
| [72437](https://github.com/vllm-project/vllm/pull/72437) | PR | aberto | 2026-12-07 | Qwen4 na API de decisões estruturadas | — | L40S | Qwen4 | — |
| [73548](https://github.com/vllm-project/vllm/issues/73548) | issue | aberta | 2026-12-11 | FlashInfer compila JIT uma variante NVFP4 depois da subida | 0.35.0 | RTX 5070 (SM120) | NVFP4 com MTP. O JIT do FlashInfer já falha neste servidor | evitar caminhos que exijam JIT; registrar no E3 |
| [73914](https://github.com/vllm-project/vllm/issues/73914) | issue | aberta | 2026-12-12 | decisões estruturadas no Qwen4 | — | — | Qwen4 | — |
| [74403](https://github.com/vllm-project/vllm/issues/74403) | issue | aberta | 2026-12-14 | rascunho Qwen3.5 avulso é reescrito como MTP e falha | — | L40S | speculative decoding com rascunho separado | usar o MTP embutido |
| [74553](https://github.com/vllm-project/vllm/pull/74553) | PR | aberto | 2026-12-15 | prefill GDN fatorado em Triton para SM89/SM120 | — | RTX 5090 e outras | Qwen3.x híbridos (futuro) | — |
| [74863](https://github.com/vllm-project/vllm/issues/74863) | issue | aberta | 2026-12-16 | a retenção padrão do cache de prefixo enche o KV em híbridos e causa preempção | 0.35.0 | GB200 | híbridos numa atualização futura; no 0.33, versão afetada [NV] | `--prefix-cache-retention-interval None` |

**Limitação:** o hardware e as versões citados são os do reporter. A ausência de uma versão ou de uma GPU no corpo não quer dizer que as outras estejam livres do problema. Só o E3 confirma o efeito na nossa pilha (vLLM 0.33.0, RTX 5090, driver 590.48.01).

## 7. Inconsistências de nomenclatura

1. "Qwen4 35B-A3B": o "35B" não inclui os 20B de embeddings n-gram nem os 2B de MTP.
2. O card da NVIDIA usa `nvidia/Qwen4-35B-NVFP4` no comando, mas o id real é `nvidia/Qwen4-35B-A3B-NVFP4`.
3. "Qwen4Exp", nas notas do vLLM, é o Qwen3.8-Flash-Next, não o Qwen4-35B-A3B.
4. "Gemma 4 12B Unified" é o `google/gemma-4-12B-it`.
5. O Ministral 3 Instruct oficial já é FP8; o BF16 fica em `…-2512-BF16`.
6. O `createdAt` do Hugging Face não é a data de lançamento.
7. O `CLAUDE.md` atribui o XML ao "template do Qwen3.8" (D3 do E0).
8. Revisão 1 deste documento: o comentário do perfil de produção cita a revisão `790f057`, mas a carregada é a `b7b02b9` (E0, D5).

## 8. Outras fontes consultadas

- `https://huggingface.co/api/models/<id>` e `/commits/main`, para cada id da seção 2.
- `https://huggingface.co/<id>/resolve/main/{config.json,chat_template.jinja,README.md}`: 9B FP8, 9B NVFP4, S5-nano, S5-nano-FP8, Qwen4, Nemotron Bolt.
- `https://recipes.vllm.ai/Qwen/Qwen3.5-9B`, `…/Qwen3.6-35B-A3B`, `…/Qwen4-35B-A3B`.
- `https://huggingface.co/blog/qwen4`.
- `https://raw.githubusercontent.com/vllm-project/vllm/{v0.33.0,v0.35.0,main}/vllm/model_executor/models/registry.py`.
- `https://pypi.org/project/vllm/#history`; `https://api.github.com/repos/vllm-project/vllm/releases`.
- `https://ai.google.dev/gemma/docs/releases`; `https://ai.google.dev/gemma/docs/gemma_4_license`; `https://mistral.ai/news/mistral-3`; `https://openmdw.ai/license/1-1/`.
- Na revisão 1, parte das informações da segunda rodada (Gemma e Ministral) foi levantada por um agente de pesquisa. As revisões e as issues desta revisão foram reconferidas diretamente.
