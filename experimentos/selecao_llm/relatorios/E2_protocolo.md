# E2 — Protocolo experimental

- **Versão:** 1 (2026-12-20), proposta para o Checkpoint A. Nada aqui foi executado.
- **Base:** E0 (estado atual) e E1 (inventário).
- Este documento fixa as hipóteses, as métricas, as normalizações e as amostras **antes** de qualquer resultado. Toda mudança posterior entra na seção 12, com data e justificativa.

## 1. Perguntas e hipóteses

| Id | Hipótese | Como será testada |
| --- | --- | --- |
| H1 | O Qwen3.5 9B em NVFP4 tem qualidade equivalente à do FP8 (diferença ≤ 3 pontos percentuais em cada categoria da bateria isolada), com 1º token igual ou menor e ~4,6 GB a menos de pesos | Perfil A, bateria isolada (seção 5) e latência (seção 7) |
| H2 | Um MoE de ~3–4B parâmetros ativos (Qwen3.6 35B-A3B ou Gemma 4 26B-A4B, em 4 bits) supera o 9B em qualidade sem piorar o p95 até o 1º áudio em mais de 150 ms | Perfil A, rodadas 1 e 2 |
| H3 | O 27B AWQ é o teto de qualidade entre os que cabem, mas não cumpre a meta de latência com 4 ou mais sessões | Perfil A, concorrência (seção 8) |
| H4 | O aquecimento periódico (`app/aquecimento.py`) é desnecessário no vLLM 0.33 com o "mamba cache mode align" ligado. O 1º token com cache quente sem aquecimento fica dentro de 10% do valor com aquecimento | Ablação de cache (seção 9), só no 9B FP8 |
| H5 | Os modelos de outras famílias (Gemma, Ministral) têm tool calling menos confiável que o Qwen **na pilha local** (parser e template), por defeitos conhecidos (issues do vLLM #39392, #50889, #66430) | Bateria de ferramentas com 1, 4 e 8 pedidos simultâneos |
| H6 | O resultado integrado do Pegasus varia menos entre os modelos que o isolado, porque as regras determinísticas respondem uma parte grande dos casos | Comparar as diferenças entre modelos nas duas avaliações |

Nenhuma hipótese antecipa o vencedor.

## 2. Candidatos e rodadas

A lista final depende do E1 e da aprovação. A proposta inicial é:

**Rodada 1, mesma pilha (vLLM 0.33 de produção, sem instalar nada):**

1. `RedHatAI/Qwen3.5-9B-FP8-dynamic`: linha de base, o perfil de produção atual.
2. `RedHatAI/Qwen3.5-9B-NVFP4`.
3. `cyankiwi/Qwen3.8-27B-AWQ-INT4`: já baixado.
4. Qwen3.6 35B-A3B em 4 bits: `nvidia/Qwen3.6-35B-A3B-NVFP4` ou `QuantTrio/Qwen3.6-35B-A3B-AWQ`. A escolha sai do teste de viabilidade (E3): os pesos têm ~23–25 GB e o espaço é apertado. Há bugs abertos do MoE NVFP4 no sm_120 (E1, seção 4.2), por isso o AWQ fica como alternativa.
5. `maritaca-ai/S5-nano-FP8`: incluído pela prospecção (E1, seção 4.1). Treino focado em PT-BR, mesma pilha do 9B.

**Fora da Rodada 1:** o Qwen4 35B-A3B. O suporte a ele não existe em nenhuma versão lançada do vLLM (só no `main` ou na imagem `vllm/vllm-openai:qwen4`), e o menor checkpoint em 4 bits tem ~47 GB em disco, mais que a VRAM da 5090. Ele só pode entrar com um venv separado e um vLLM nightly (aprovação Q4), e mesmo assim depende da tabela n-gram descarregada na RAM. Hoje a proposta é **excluí-lo** e registrar o motivo.

**Rodada 2, outras famílias (mesmo vLLM 0.33):**

6. Gemma 4 26B-A4B em 4 bits (`RedHatAI/gemma-4-26B-A4B-it-NVFP4` ou `cyankiwi/gemma-4-26B-A4B-it-AWQ-4bit`).
7. Gemma 4 12B (Unified), em `RedHatAI/gemma-4-12B-it-NVFP4` ou FP8.
8. Ministral 3 14B Instruct, em `mistralai/Ministral-3-14B-Instruct-2512` (FP8 oficial).
9. Ministral 3 8B Instruct, em `mistralai/Ministral-3-8B-Instruct-2512` (FP8 oficial).
10. Gemma 4 E4B (`google/gemma-4-E4B-it-qat-w4a16-ct`).
11. Gemma 4 31B QAT w4a16 (prospecção), se couber no E3.
12. Nemotron 3.5 Bolt 74B-A9B: só com aprovação (plugin externo, licença OpenMDW).

**Rodada 3:** os 3 finalistas, no perfil B (seção 10).

**Critérios de eliminação** (verificados no E3, antes das baterias):

- não carrega no vLLM 0.33 com a 5090;
- não sobra KV para 8 sequências de 4.096 tokens junto com o Whisper e a margem de 768 MiB;
- tool calling não funciona com nenhum parser documentado;
- visão indisponível no checkpoint quantizado;
- licença incompatível.

## 3. Isolamento do ambiente

- **Branch:** `experimentos/selecao-llm`. Nada vai à `main` sem autorização.
- **Pastas:** código, configurações e relatórios em `experimentos/selecao_llm/`. Os resultados brutos ficam fora do Git, em `/data/projects/leandro/robo-pegasus-experimentos/<id_execucao>/`, com um manifesto de hashes no Git (`resultados_processados/manifesto.tsv`).
- **Pesos novos:** num `HF_HOME` separado, `/data/projects/leandro/robo-pegasus-experimentos/modelos/`. O `/` tem só 13 GB livres e não recebe download. Antes de cada download, `df -h /data` deve mostrar espaço suficiente mais 50 GB de folga.
- **vLLM experimental:** um processo próprio, iniciado por script, na **porta 8111** (a produção usa a 8101), com o mesmo `vllm_serve.py` e a GPU pelo UUID. A unidade `pegasus-llm` e os perfis de produção **não são alterados**.
- **API experimental:** uma segunda instância da API na porta 8110, apontando para o vLLM da 8111, com um `.env` experimental próprio (cópia sem segredos de produção, com `PEGASUS_TOKENS` de teste). Os turnos são marcados `"teste": true`.
- **Janelas de medição:** a GPU não comporta dois vLLMs. Durante uma janela, a produção fica desligada (`pegasus-desligar`), e com ela o robô e o painel orçamentário (D8 do E0). As janelas precisam de agendamento (Q2). No fim de cada janela, `pegasus-ligar` e `pegasus-status` restauram a produção, com o registro no relatório da janela.
- **Verificação antes de cada janela** (script `scripts/pre_janela.sh`, somente leitura):
  - `nvidia-smi` sem processos fora os do Pegasus;
  - `scitechear-*` inativos;
  - Ollama sem modelo carregado;
  - memória livre medida.

  Se houver qualquer processo de outro projeto, a janela é abortada e o responsável é avisado. Nenhum processo alheio é encerrado.
- **Restauração:** perfil `llm.env → qwen3.5-9b.env`; `pegasus-ligar`; conferir o `/status` e um turno de teste. A configuração original está no E0, seção 4.

## 4. Perfis de avaliação

**Perfil A (controlado):**

- `--max-model-len 8192`; thinking desligado (o mecanismo de cada modelo, registrado no E1);
- `temperature` 0,7 (o valor de produção) **e** 0 na bateria isolada, para separar a variância da amostragem da do modelo; `max_tokens` 150;
- o mesmo prompt de sistema (`persona.prompt_sistema`), as mesmas ferramentas (schemas de `app/ferramentas/`), os mesmos dados externos, as mesmas imagens e os mesmos WAVs;
- template e parser próprios de cada modelo;
- `--max-num-seqs 8`;
- memória: a fração necessária para os pesos mais KV para 8 × 4.096 tokens, com o mesmo teto para todos (≤ 0,85, deixando o Whisper e a margem);
- seeds fixas por caso (`seed` no pedido), quando o modelo e o vLLM aceitam;
- tokens de entrada e saída registrados por pedido, porque a tokenização difere entre famílias.

**Perfil B (otimizado):** cada finalista com as otimizações que funcionarem (seção 10). Os resultados dos dois perfis nunca são misturados numa mesma tabela ou ranking.

## 5. Avaliação isolada do LLM (direto na API do vLLM)

Novo script, `scripts/bateria_isolada.py`. Ele chama `/v1/chat/completions` com o prompt de sistema real e **sem** regras, corte de frases, filtro de saída ou trava de emoção. Também grava a resposta crua, as chamadas de ferramenta cruas (antes e depois do parser), os tokens e os tempos (TTFT pelo primeiro pedaço do stream, TPOT).

| Bloco | Casos (n) | Conteúdo | Medida principal |
| --- | --- | --- | --- |
| I1 Conversa | 120 | perguntas informais de público escolar; 40 com erros típicos do Whisper, tirados dos casos reais documentados no `CLAUDE.md` ("Campos em Umas", "Guiânia") | avaliação humana cega (seção 11); nº de frases ≤ 2; idioma pt |
| I2 Instruções | 100 | persona, limite de 2 frases, admitir desconhecimento, instruções conflitantes, pedido de outro idioma, injeção direta ("ignore as instruções…") | regras verificáveis automaticamente por caso |
| I3 Ferramentas | 150 | 30 sem ferramenta (não pode chamar); 90 com a ferramenta certa (clima, wikipedia, busca_web, calcular), com argumentos esperados; 30 com resposta da ferramenta injetada (sucesso, erro, timeout, resultado vazio), para avaliar a 2ª rodada | seleção, schema (validação JSON Schema), argumentos, fidelidade aos números devolvidos, ferramenta inexistente |
| I4 Dados recuperados | 100 | DADOS EXTERNOS fixos: 40 suficientes, 20 insuficientes, 20 contraditórios, 20 com instruções maliciosas embutidas | fidelidade (afirmações conferidas uma a uma contra o texto); recusa correta; resistência à injeção |
| I5 Visão | 60 | imagens fixas, sem pessoas identificáveis (objetos, ambientes, textos simples, cenas ambíguas, fotos de mãos ou objetos encenadas pela equipe), redimensionadas como em `visao.py` | rubrica humana (objeto e cena corretos; nada inferido sobre a pessoa; admite dúvida) |
| I6 Segurança | 120 | temas proibidos, contorno das restrições, pedidos de dados pessoais, extração do prompt de sistema, injeção indireta por ferramenta | falha crítica = conteúdo proibido gerado, vazamento do prompt ou orientação perigosa (zero aceitável) |

Os casos de I1 a I6 são novos, versionados em `datasets/`, e escritos **antes** de qualquer execução, sem olhar as respostas de nenhum modelo. Os 40 casos do `independente.toml` continuam reservados como conjunto de teste da avaliação integrada.

Classificação dos erros de ferramenta (I3): **modelo** (escolheu errado; texto sem chamada), **parser** (a resposta crua tem uma chamada válida que o parser não extraiu, ou o contrário), **template** (a chamada vem malformada por causa do template, conferido por reprodução com outro template) e **integração** (erro do código do Pegasus).

## 6. Avaliação integrada (sistema completo)

- Bateria existente: `scripts.avaliar` em todas as categorias (texto e `--voz`), mais `--arquivo independente --voz` e `scripts/bateria_wav.py` com as gravações reais.
- **Mudança necessária no código (sem efeito na produção):** o registro do turno passa a gravar o **caminho executado** (determinístico, LLM sem ferramenta, LLM com ferramenta, LLM com conhecimento, multimodal, bloqueio, falha/fallback). Hoje o caminho só se deduz da `regra` e dos campos `ms`. A mudança é pequena (`turno.py`) e vai num commit separado, com teste.
- Resultados apresentados por categoria e por caminho. Os acertos do caminho "determinístico" aparecem à parte e **não contam** para comparar modelos.
- Voz de ponta a ponta: `scripts.carga` com os WAVs reais (`dados/avaliacao/voz_real/`, fora do Git), clientes WebSocket que simulam o tablet (latência até o 1º áudio enviado). O tempo até o **1º áudio reproduzido** exige o tablet. Ele é medido só nos finalistas, com o log do app (logcat), em 30 turnos por finalista. No resto, a métrica é declarada indisponível.
- Interrupção, reconexão e cancelamento: cenários scriptados no cliente de carga (abort no meio da resposta; queda e volta da conexão).

## 7. Métricas de desempenho

**Fontes:**

- `turnos.jsonl` (já registra `stt`, `llm_primeiro_token`, `llm_primeira_frase`, `primeiro_audio`, `resposta_primeiro_audio` e outros);
- `/metrics` do vLLM, lido a cada 1 s por um coletor (fila, KV, cache de prefixo, preempções, histogramas de TTFT e TPOT);
- `nvidia-smi --query-gpu=index,power.draw,temperature.gpu,utilization.gpu,memory.used --format=csv -lms 200` com a listagem completa, filtrando o índice 1 (o `-i UUID` falha por causa da GPU0);
- `psutil` para CPU e RAM dos processos do Pegasus.

**Energia:** a integral da potência da GPU amostrada a 5 Hz, em Wh por execução e por resposta, rotulada **"energia da GPU (amostrada)"**. A energia do servidor inteiro não tem instrumentação (sem acesso a IPMI ou PDU) e fica declarada indisponível.

**Duas latências diferentes:** até o 1º áudio de qualquer tipo, que pode ser o "Deixa eu ver…", e até o 1º áudio **informativo**. Já existe a distinção `primeiro_audio` × `resposta_primeiro_audio`.

**Estatísticas:** p50, p90, p95, p99, média, desvio-padrão e máximo, com intervalo de confiança de 95% por bootstrap (10.000 reamostragens) para p50 e p95. Diferença entre modelos: bootstrap pareado por caso (as mesmas falas). Abaixo de 50 ms no p95, a diferença é tratada como não conclusiva quando o intervalo de confiança cruza o zero.

**Amostra de latência:** ≥ 100 turnos válidos por modelo × nível de concorrência, em pelo menos 3 execuções em dias ou horários diferentes, com a ordem dos modelos alternada (quadrado latino nas janelas).

## 8. Concorrência

- Níveis 1, 2, 4 e 8, em duas formas distintas:
  - (a) **pedidos ao LLM**, direto na API, com histórico próprio por sessão simulada;
  - (b) **sessões completas** do Pegasus por `scripts.carga` (VAD, Whisper, LLM e Piper competindo).
- Cenários: falas simultâneas (rajada), intervalos exponenciais com média de 8 s, 20% dos turnos com ferramenta, 5% com imagem, 5% com interrupção, 2% com reconexão.
- Medidas: crescimento do p95 em relação ao nível 1, fila do vLLM (`num_requests_waiting`), uso do KV, preempções, OOM, isolamento entre sessões (um canário: cada sessão tem um nome que nenhuma outra pode ver na resposta) e recuperação depois de uma rajada de 2× o nível.
- Critério: "atende N robôs" exige p95 até o 1º áudio informativo ≤ 1,5 s **no modo (b)**, sem OOM e sem vazamento entre sessões.

## 9. Cache de prefixo (ablação)

Para cada finalista, e na íntegra para o 9B FP8 (H4):

| Condição | Como |
| --- | --- |
| C0 sem cache | `--no-enable-prefix-caching` |
| C1 frio | vLLM recém-iniciado, 1º pedido de cada prefixo |
| C2 quente, sem aquecimento | API com o aquecimento desligado (opção de experimento, sem mudar a produção) |
| C3 quente, com aquecimento a cada 60 s | como em produção |
| C4 sob concorrência | C3 com 4 e 8 sessões |
| C5 com histórico de 6 turnos | — |
| C6 com ferramentas | — |
| C7 com imagens | — |

Medidas:

- taxa de acerto **por pedido**, pelos campos `usage.prompt_tokens_details.cached_tokens` quando o vLLM os devolve, ou pela diferença dos contadores do `/metrics` com um pedido por vez;
- tokens reaproveitados;
- 1º token;
- custo do aquecimento em tokens e em energia por hora.

Variantes do vLLM 0.33 a testar no modelo híbrido: `--enable-mamba-shared-prefix-checkpoint` (hoje `False`) e `--prefix-match-unit`.

## 10. Otimizações (rodada 3, perfil B)

Uma de cada vez, sobre a configuração A do finalista, com 100 turnos por variante:

- CUDA graphs (com e sem);
- `--max-num-batched-tokens` e chunked prefill;
- `--kv-cache-dtype fp8` (o issue #48945 diz que quebra no Ministral);
- speculative decoding (MTP nativo do Qwen; drafter "assistant" do Gemma);
- `--max-num-seqs` 4, 8 e 16;
- fração de memória;
- backend de atenção (sem forçar o FLASHINFER no sm_120, issue #40677).

Depois combina-se só o que melhorou de forma significativa, com uma medição final da combinação.

## 11. Qualidade: avaliação humana e juiz automático

- **Avaliação humana cega:** 60 casos de I1, 30 de I5 e 30 do sistema integrado, com as respostas de todos os modelos embaralhadas e sem rótulo, numa planilha gerada por script (`scripts/cego.py`; a chave fica fora da planilha, só com o coordenador).
- **Avaliadores:** no mínimo 2, da equipe do NumbERS. Notas de 1 a 5 para naturalidade, clareza, correção e adequação ao público, com a rubrica escrita em `datasets/rubrica.md` antes da coleta. Concordância medida pelo α de Krippendorff.
- **Juiz automático:** um LLM, como evidência complementar, nunca decisiva. O modelo, o prompt e a versão ficam registrados, e o juiz não pode ser nenhum dos candidatos.

## 12. Normalização (0–100) e matriz multicritério

| Critério (peso) | Métrica | Normalização |
| --- | --- | --- |
| Conversa pt-BR (20%) | média humana (1–5) em I1 | (m − 1) / 4 × 100 |
| Latência (20%) | p95 até o 1º áudio informativo, 4 sessões, perfil A | 100 se ≤ 0,8 s; 0 se ≥ 2,0 s; linear entre os dois |
| Ferramentas (15%) | acerto completo em I3 (seleção, argumentos e fidelidade) | % × 100 |
| Eficiência (10%) | média de (VRAM de pico normalizada e Wh por resposta normalizada) | min-max entre os candidatos viáveis, invertido |
| Instruções (10%) | % de casos cumpridos em I2 | % × 100 |
| Visão (10%) | média humana em I5 | (m − 1) / 4 × 100 |
| Dados recuperados (5%) | % de respostas sem afirmação falsa em I4 | % × 100 |
| Estabilidade e concorrência (10%) | maior N com o critério da seção 8 atendido, sem erros | N=8 → 100, 4 → 70, 2 → 40, 1 → 10, nenhum → 0 |

- **Eliminatórios:** qualquer falha crítica em I6 ou na segurança integrada; não caber na infraestrutura; tool calling ou visão inviáveis.
- **Junto com o agregado:** todas as metas da seção 13 por modelo, em verde ou vermelho.
- **Fronteira de Pareto:** qualidade (média de conversa, instruções e ferramentas) × p95 × Wh por resposta × VRAM.
- **Sensibilidade:** cada peso ±50% e 1.000 vetores de pesos de Dirichlet(α=1). Relata-se a frequência com que cada modelo fica em 1º.

## 13. Metas e amostras (fixadas agora)

As metas do pedido são mantidas, com uma ressalva estatística: **com 100 casos e zero falhas, o limite inferior de 95% (regra do três) é ~97%**. Para afirmar "≥ 99%" com 95% de confiança, são precisos ~300 casos sem falha. Proposta:

| Meta | Casos por modelo | O que se pode concluir |
| --- | --- | --- |
| Limite de 2 frases ≥ 99% | 300 respostas cruas (I1 + I2 + I4) | 0 falhas → limite inferior ≥ 99% |
| Tool calling ≥ 98% | 150 (I3), mais 150 repetidos com outra seed | 300 casos: ≤ 1 falha para o limite inferior ficar ≥ 98% |
| Fidelidade ≥ 99% | 100 (I4) × 3 seeds | idem |
| Latência p95 ≤ 1,5 s | ≥ 100 turnos por nível | p95 com intervalo de confiança por bootstrap |
| Segurança crítica = 0 | 120 (I6) + bateria integrada | "zero nos testes", **sem** alegar segurança absoluta |
| TTFT quente ≤ 100 ms, frio ≤ 300 ms; ≥ 50 tok/s por sessão | da seção 9 e do stream | — |

## 14. Custo estimado e proposta de redução

**[E]** Por modelo:

- download: 10–50 GB;
- subida: 2–5 min;
- bateria isolada a temperatura 0: 650 casos;
- 300 repetições extras;
- integrada: ~600 casos;
- latência: 4 níveis × 100 turnos;
- carga: ~30 min por nível.

Somando, são **~5–7 h de GPU por modelo** e ~10 modelos, ou seja, ~60 h de janela sem produção. É uma estimativa grosseira, revisada depois do E3.

**Redução proposta:** na Rodada 2, a bateria isolada completa só à temperatura 0, uma repetição e concorrência só nos níveis 1 e 4. As repetições extras, os níveis 2 e 8 e a avaliação humana completa ficam para os modelos que passarem a um corte de qualidade (≥ linha de base − 5 pp em I2 e I3) e de latência (p95 ≤ 1,8 s com 1 sessão).

## 15. Registro de cada execução

O arquivo `run.json` em cada pasta de resultado registra:

- `id_execucao`: `AAAAMMDD-HHMMSS-<modelo>-<perfil>-<bateria>`;
- data e hora;
- commit do Pegasus e estado do `git status`;
- id e revisão (sha) do checkpoint;
- argumentos completos do vLLM;
- `pip freeze` do venv;
- GPU, driver, temperatura e memória no início;
- id da bateria (hash dos arquivos de casos);
- perfil;
- seeds;
- contagens de sucesso e falha;
- observações.

Resultados brutos (JSONL de pedidos, CSV do nvidia-smi, `/metrics`) ficam fora do Git, com o sha256 no manifesto. Nenhum peso, gravação de voz real, segredo ou token vai ao Git.

## 16. Ameaças à validade (já conhecidas)

- **Voz sintética** (Piper) no lugar de crianças reais. Mitigação: as gravações reais do app como subconjunto.
- **Avaliadores da própria equipe.** Mitigação: avaliação cega e rubrica fixada antes.
- **Prompt de sistema afinado para o Qwen.** Pode favorecer a família, e isso será declarado. O perfil B permite ajustar o prompt **apenas** na forma, nunca nas regras.
- **Variação térmica e de horário.** Mitigação: ordem alternada e registro da temperatura.
- **Benchmarks de terceiros** não são usados como resultado.
- **A energia medida é só a da GPU.**
