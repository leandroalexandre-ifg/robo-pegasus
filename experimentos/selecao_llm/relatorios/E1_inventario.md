# E1 — Inventário técnico dos modelos

- **Data da consulta:** 2026-12-20.
- **Fontes:** API do Hugging Face (`/api/models/<id>?blobs=true`, que soma os `.safetensors`), `config.json`, `chat_template.jinja` e `README.md` de cada checkpoint, `registry.py` do vLLM nas tags v0.33.0 e v0.35.0 e no `main`, as notas de versão e as issues do vLLM e o vLLM Recipes.
- **Nenhum peso foi baixado.** Nenhum checkpoint foi carregado na pilha local: toda a compatibilidade abaixo é **documental** até o E3.

Legenda: **[F]** verificado em fonte primária (URLs na seção 6); **[E]** estimativa; **[NV]** não verificado. O "tamanho" é o de disco. A VRAM de pesos estimada ≈ tamanho em disco **[E]**, sem KV, estado GDN, CUDA graphs, o Whisper (2,4 GB, medido) e a margem.

## 1. Premissas do pedido conferidas

| Premissa | Situação |
| --- | --- |
| Qwen3.5 9B NVFP4 existe | **Sim:** `RedHatAI/Qwen3.5-9B-NVFP4` (2026-11-05, 9,36 GB, com pesos MTP) e `AxionML/Qwen3.5-9B-NVFP4` (ModelOpt) [F] |
| Qwen3.6 35B-A3B NVFP4 | **Sim:** `nvidia/Qwen3.6-35B-A3B-NVFP4` (23,42 GB) e `RedHatAI/...-NVFP4` (25,04 GB, "preliminary"). A visão no NVFP4 da NVIDIA é [NV] (`pipeline_tag` text-generation) |
| "Qwen4 35B-A3B" | **Existe** (`Qwen/Qwen4-35B-A3B`, 2026-12-03), mas: (1) são 35B + **20B de embeddings n-gram** + 2B de MTP, com o BF16 em 113,65 GB e o NVFP4 em **46,88 GB**; (2) `Qwen4MoeForConditionalGeneration` **não está** no vLLM 0.33 nem no 0.35, só no `main` ou na imagem `vllm/vllm-openai:qwen4`; (3) tokenizador próprio, com `--trust-remote-code`. Não roda na pilha atual nem cabe inteiro na 5090 [F] |
| "Gemma 4 12B Unified" | **Existe** como `google/gemma-4-12B-it` ("Unified" é o nome da arquitetura, `Gemma4UnifiedForConditionalGeneration`; vLLM ≥ 0.23) [F] |
| Gemma 4 26B-A4B, E4B | Existem: `google/gemma-4-26B-A4B-it`, `google/gemma-4-E4B-it` [F] |
| Ministral 3 8B/14B Instruct | Existem com o sufixo `-2512`; **o repositório Instruct oficial já vem em FP8** [F] |
| "Pegasus e SciTech nunca simultâneos" | Diverge do `CLAUDE.md` e da configuração atual (E0, D7). Precisa de confirmação (Q1) |
| vLLM 0.33 "instalado e atual" | O 0.33.0 está instalado. Já saíram o 0.34.0 (2026-11-16) e o 0.35.0 (2026-12-08) [F] |

## 2. Tabela comparativa

| Modelo / checkpoint | Licença | Arquitetura | Parâm. totais / ativos | Modalidades | pt | Parser de ferramentas (vLLM) | Thinking (desligar) | Quantização (método) | Disco | Cabe na 5090 com o Whisper? [E] | vLLM 0.33 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `RedHatAI/Qwen3.5-9B-FP8-dynamic` (produção) | Apache-2.0 | denso híbrido (3 GDN : 1 atenção), 32 camadas | 9B / 9B | texto, imagem, vídeo | "201 línguas"; pt não citado | `qwen3_coder` | `enable_thinking: false` | FP8 W8A8 (llm-compressor) | 14,01 GB | sim (medido: 15,2 GB no processo) | sim (em uso) |
| `RedHatAI/Qwen3.5-9B-NVFP4` | Apache-2.0 | idem | idem | idem [NV no quantizado] | idem | `qwen3_coder` | idem | NVFP4 (llm-compressor), com MTP | 9,36 GB | sim, folgado | provável (mesma classe; NVFP4 em sm_120 a testar) |
| `cyankiwi/Qwen3.8-27B-AWQ-INT4` | Apache-2.0 | denso híbrido, 64 camadas | 27B / 27B | texto, imagem | não declarado | `qwen3_coder` | `enable_thinking: false` (também `reasoning_effort`) | AWQ INT4 (compressed-tensors) | 21,02 GB | sim, só sem o SciTech (perfil 0,85, já usado em novembro) | sim (já usado) |
| `nvidia/Qwen3.6-35B-A3B-NVFP4` | Apache-2.0 | MoE híbrido, 256 especialistas, 40 camadas | 35B / 3B | texto, imagem, vídeo [visão NV no NVFP4] | não declarado | `qwen3_coder` | `enable_thinking: false` | NVFP4 (ModelOpt) | 23,42 GB | apertado: sobram ~5–6 GB para KV, grafos e margem | classe presente; receita para RTX 5090 com `modelopt_fp4` [F] |
| `QuantTrio/Qwen3.6-35B-A3B-AWQ` | Apache-2.0 | idem | idem | idem | idem | idem | idem | AWQ (comunitário) | 25,46 GB | muito apertado | provável |
| `Qwen/Qwen4-35B-A3B` (qualquer quantização) | Apache-2.0 | MoE híbrido + Qwen Sparse Attention + n-gram | 35B (+20B n-gram, +2B MTP) / 3B | texto, imagem, vídeo | não declarado | `qwen4` | `reasoning_effort=off` | NVFP4 de 46,88 GB; FP8 de 60,17 GB | ≥ 45,7 GB | **não** inteiro; só com a tabela n-gram descarregada na RAM (receita) [NV na 5090] | **não** (só nightly) |
| `RedHatAI/gemma-4-26B-A4B-it-NVFP4` | Apache-2.0 | MoE (128 especialistas, 8+1 ativos), atenção local/global | 25,2B / 3,8B | texto, imagem | 140+ línguas no pré-treino; pt não listado | `gemma4` (+ `--reasoning-parser gemma4`) | template com `enable_thinking` false por padrão; emite canal vazio | NVFP4 W4A4 (llm-compressor) | 16,42 GB | sim | classe presente (≥ 0.19) |
| `cyankiwi/gemma-4-26B-A4B-it-AWQ-4bit` | Apache-2.0 | idem | idem | idem | idem | idem | idem | AWQ INT4 | 17,19 GB | sim | idem |
| `google/gemma-4-12B-it` (Unified) → `RedHatAI/gemma-4-12B-it-NVFP4` ou `-FP8-Dynamic` | Apache-2.0 | denso, sem codificador separado, 48 camadas | 11,95B | texto, imagem, **áudio** (≤ 30 s) | idem | `gemma4` | idem | NVFP4 de 10,26 GB; FP8 de 15,04 GB ("preliminary"); QAT w4a16 oficial (issue #71394) | 10–15 GB | sim | classe presente (≥ 0.23) |
| `google/gemma-4-E4B-it-qat-w4a16-ct` | Apache-2.0 | denso com PLE, 42 camadas | 4,5B efetivos (8B com embeddings) | texto, imagem, **áudio** | idem | `gemma4` | sem canal vazio | QAT W4A16 oficial | 11,51 GB | sim | sim (≥ 0.19) |
| `mistralai/Ministral-3-14B-Instruct-2512` | Apache-2.0 | denso, LM de 13,5B + visão de 0,4B | ~13,9B | texto, imagem | **pt listado** | `mistral` (+ `--tokenizer-mode/--config-format/--load-format mistral`) | não tem (o Instruct não raciocina) | **FP8 oficial** | 15,73 GB | sim | sim (≥ 0.12); issues #66113 e #71342: usar o formato mistral |
| `mistralai/Ministral-3-8B-Instruct-2512` | Apache-2.0 | denso, LM de 8,4B + visão de 0,4B | ~8,9B | texto, imagem | **pt listado** | `mistral` | não tem | FP8 oficial | 10,42 GB | sim | sim |

**Observações por família:**

- **Qwen3.5/3.8/3.6:** mesma família de classes (`Qwen3_5*`). O 3.8 não é uma arquitetura nova. O cache de prefixo usa o modo híbrido "align" (E0). MTP nativo para speculative decoding em todos.
- **Gemma 4:**
  - Amostragem recomendada: temp 1,0, top_p 0,95, top_k 64.
  - Riscos verificados na pilha de serviço: #39392 (o parser `gemma4` gera `<pad>` sob pedidos **concorrentes** com ferramentas; aberta e atualizada em 2026-12-10), #50889 (`finish_reason=tool_calls` com a lista vazia), #66430 (template com thinking desligado depois do resultado de ferramenta) e #40677 (não forçar o FLASHINFER no sm_120).
  - Drafters MTP oficiais: `google/gemma-4-*-it-assistant`.
  - Janela deslizante: a taxa real de acerto do cache de prefixo no nosso prompt é [NV].
- **Ministral 3:**
  - Recomenda temperatura < 0,1.
  - Sem MTP oficial.
  - Issues: #48945 (KV em fp8 quebrado), #53481 (o FLASHINFER degenera no sm_120 com o Mistral3) e #71342 (vLLM **0.33.0**: o formato HF pula o projetor da visão).
- **Saídas estruturadas:** no vLLM dependem do backend de gramática, não do modelo. Será verificado no E3 com o JSON restrito que a divergência já usa (`llm.extrair_respostas`).
- **Português:** nenhum card publica uma medida para pt-BR; só a Mistral lista o pt. Toda afirmação de qualidade em português fica para a medição local.
- **Benchmarks dos cards** (MMLU-Pro, Tau2 etc.): são de terceiros, em BF16 e com thinking, e **não serão usados** como resultado.

## 3. Inconsistências de nomenclatura

1. "Qwen4 35B-A3B": o nome é correto, mas o "35B" esconde mais 20B de embeddings n-gram e 2B de MTP. Ele não é comparável a um "35B-A3B" comum em memória.
2. O card da NVIDIA usa `nvidia/Qwen4-35B-NVFP4` no comando, mas o id real é `nvidia/Qwen4-35B-A3B-NVFP4`.
3. "Qwen4Exp", nas notas do vLLM, é o Qwen3.8-Flash-Next, não o Qwen4-35B-A3B.
4. "Gemma 4 12B Unified": o id é `google/gemma-4-12B-it`.
5. "Ministral 3 … FP8 ou 4 bits": o repositório Instruct oficial já é FP8; o BF16 fica em `…-2512-BF16`.
6. O `createdAt` do Hugging Face não é a data de lançamento. Ex.: o repositório do Gemma 4 E4B foi criado em 2026-03-02 e o modelo foi lançado em 2026-03-31.
7. O `CLAUDE.md` atribui o XML das chamadas ao "template do Qwen3.8", mas o do Qwen3.5 também usa `<function=…>`.

## 4. Prospecção complementar

### 4.1 Candidatos novos [F, salvo marcação]

| Id | Data (HF) | Licença | Arquitetura / parâmetros | Modalidades | pt | Parser | Pesos | vLLM 0.33 | Por que considerar / risco |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `maritaca-ai/S5-nano` (e `-FP8`) | 2026-11-02 | Apache-2.0 | Qwen3.5-4B com pré-treino continuado em PT-BR; híbrido GDN; 4,66B; MTP | texto, imagem | **nativo PT-BR** | `qwen3_coder` | FP8 oficial de 5,8 GB | sim (mesma classe do 9B) | O único com foco em PT-BR, na mesma pilha da produção. Risco: só 4B; tool calling afirmado sem número próprio. Benchmarks do fabricante não usados como resultado |
| `google/gemma-4-31B-it` (QAT w4a16) | 2026-03-11 | Apache-2.0 | denso, 30,7B | texto, imagem | 140+ línguas | `gemma4` | 23,3 GB | sim | Teto denso de outra família; memória apertada com o Whisper (~4–5 GB livres [E]) |
| `nvidia/NVIDIA-Nemotron-3.5-Bolt-74B-A9B-24GB` | 2026-10-15 | OpenMDW-1.1 | Mamba-2 + Transformer, LatentMoE 74B / 9B ativos, especialistas em 2 bits | texto, imagem, vídeo | "Brazilian Portuguese" listado | `qwen3_coder` + plugin de raciocínio | 24,1 GB | [NV] (plugin externo) | O maior "efetivo" que cabe; risco de memória (~26,5 GB com o Whisper [E]), 2 bits e plugin externo. Licença a revisar |
| `thinkingmachines/Inkling-2-Mini` | 2026-11-20 | Apache-2.0 | MoE com laço, 26,4B / 3,4B ativos | texto, imagem | "multilíngue" | `inkling` | ~20 GB (NVFP4) | **não** (exige 0.35) | O raciocínio "não desliga totalmente" e o card avisa de menor confiabilidade com ferramentas: **descartar** |
| `LiquidAI/LFM2.5-24B-A2B` | 2026-10-12 | lfm1.0 (restrição comercial) | MoE 24B / 2B ativos | só texto | pt listado | `lfm2` | 24,7 GB (FP8) | [NV] | Sem visão (requisito funcional) e o card desaconselha tarefas de conhecimento: **descartar** |

**Descartados, com o motivo:**

- Nemotron 3 Nano Omni: card "English only".
- Nemotron 3.5 Lightning: sem pt.
- Mistral Small 4, Medium e Large: grandes demais.
- Voxtral Mini Realtime: é ASR, possível alternativa ao Whisper, fora deste escopo.
- Llama e Phi: sem lançamento em 2026 encontrado.
- GLM-4.7-Flash: en/zh.
- MiniCPM-V-4.7: derivado do Qwen3.5-MoE.
- Kimi, DeepSeek, MiniMax, Step-5: centenas de bilhões de parâmetros.
- Granite 4.2: só texto.
- gpt-oss-20b: 2025, só texto.
- Tucano2: contexto de 4K, só texto.
- Molmo3: só inglês.

**Proposta:** incluir o **S5-nano FP8** na Rodada 1, porque usa a mesma pilha e a hipótese de ganho em PT-BR é relevante, e o **Gemma 4 31B QAT** na Rodada 2, condicionado à memória no E3. Nemotron Bolt só com aprovação (plugin externo e licença).

### 4.2 Estado do vLLM [F]

- **Versões:** 0.33.0 (2026-11-02, instalada), 0.34.0 (2026-11-16) e 0.35.0 (2026-12-08, a atual).
- **Mudanças que afetariam a produção numa atualização:**
  - 0.34: `gpu_memory_utilization` padrão = 1,0 com KV extensível; `--block-size` padrão 64; `--mamba-cache-mode` sem efeito.
  - 0.35: `--mamba-cache-mode` removido; **`--prefix-match-unit` explícito passa a falhar na subida** se os acertos caírem para bloco inteiro (#68934); CUDA 13.2.1 e FlashInfer 0.7.6.
  - **Não atualizar a produção sem uma janela de testes.**
- **Cache de prefixo híbrido:**
  - `--enable-mamba-shared-prefix-checkpoint` já existe no 0.33 (hoje `False`). Ele guarda o estado GDN na junção do prefixo comum e pode substituir o aquecimento (H4 do E2).
  - A issue #45238 descreve exatamente o acerto de 0% observado em novembro.
  - A issue #74863 diz que a retenção padrão do cache pode encher o KV em híbridos e causar preempção (versão afetada [NV]).
- **NVFP4 no sm_120:**
  - Há kernels nativos (FlashInfer CUTLASS).
  - Problemas abertos:
    - #62820: o autotune do `fp4_gemm` muda tokens a temperatura 0 no Qwen3.8-27B NVFP4 numa 5090.
    - #67914: o MoE `flashinfer_b12x` devolve lixo no sm_120.
    - #65139: acesso ilegal de memória com MTP, **regressão do 0.33.0** no sm_120.
    - #73548: compilação JIT do FlashInfer depois da subida. **Relevante:** o JIT do FlashInfer já falha neste servidor (`CLAUDE.md`).
    - #72288: os pesos W4A16 (Marlin) ficam mais perto do BF16 que o W4A4 no sm_120.
  - Consequência: os NVFP4 (sobretudo os MoE) têm **risco técnico alto** na pilha atual e precisam de um teste de determinismo e qualidade no E3.
- **KV em fp8:** suportado. Nos híbridos o ganho é pequeno, porque só 1 em cada 4 camadas tem KV [E].
- **MTP:** `Qwen3_5MTP` e `Qwen3_5MoeMTP` estão no 0.33. A issue #38182 diz que o MTP reduz a taxa de acerto do cache de prefixo, e a #65139 aponta um problema com MTP no sm_120.

## 5. Proposta de inclusão e exclusão para o E3 (viabilidade)

| Modelo | Proposta | Motivo |
| --- | --- | --- |
| Qwen3.5 9B FP8 | incluir (linha de base) | produção |
| Qwen3.5 9B NVFP4 | incluir | mesmo parser e arquitetura; isola o efeito da quantização |
| Qwen3.8 27B AWQ | incluir | já baixado; teto de capacidade denso |
| Qwen3.6 35B-A3B NVFP4 | incluir, com risco de memória | MoE barato por token; verificar a visão no checkpoint |
| Qwen4 35B-A3B | **excluir por ora** | vLLM não lançado, ≥ 46 GB, `trust-remote-code`; reavaliar quando houver vLLM estável com suporte e um checkpoint de ≤ 25 GB |
| Gemma 4 26B-A4B 4 bits | incluir | MoE de outra família; risco de parser sob concorrência (#39392) |
| Gemma 4 12B | incluir | denso médio, áudio nativo (fora do escopo funcional) |
| Ministral 3 14B FP8 | incluir | pt declarado, FP8 oficial |
| Ministral 3 8B FP8 | incluir | comparável ao 9B atual |
| Gemma 4 E4B | incluir só se sobrar janela | provavelmente abaixo do 9B em qualidade [H] |

## 6. URLs consultadas

- `https://huggingface.co/api/models/<id>?blobs=true`, para cada id citado.
- `https://huggingface.co/<id>/resolve/main/{README.md,config.json,chat_template.jinja}`.
- `https://recipes.vllm.ai/Qwen/Qwen3.5-9B`, `…/Qwen3.6-35B-A3B`, `…/Qwen4-35B-A3B`.
- `https://huggingface.co/blog/qwen4`.
- `https://raw.githubusercontent.com/vllm-project/vllm/{v0.33.0,v0.35.0,main}/vllm/model_executor/models/registry.py`.
- `https://api.github.com/repos/vllm-project/vllm/releases`.
- Issues do vLLM: #39392, #40677, #47906, #48945, #50889, #53481, #66113, #66430, #69083, #71342, #71394, #71847, #72244, #72437, #73914.
- `https://ai.google.dev/gemma/docs/releases`, `https://ai.google.dev/gemma/docs/gemma_4_license`, `https://mistral.ai/news/mistral-3`.
