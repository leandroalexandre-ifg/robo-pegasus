# Resposta ao parecer do auditor sobre o Checkpoint A

- **Parecer recebido sobre:** commit `fb05fd07ef195bd154aea607e159d31ef83bc88c`.
- **Revisões documentais:** 2 (commit `516a7ba`, resposta ao primeiro parecer) e **3** (resposta ao segundo parecer, sobre o commit `516a7ba`, e à restrição absoluta sobre o SciTech Ear), ambas no branch `experimentos/selecao-llm` em 2026-12-20.
- **Revisão 4** (ponto de controle A1): resposta ao terceiro parecer, sobre o commit `ab3d958` (matriz 3).
- A primeira matriz abaixo é a do primeiro parecer, com as linhas E0.3, E0.6, Q1 e Q9 atualizadas na revisão 3. A segunda matriz é a do segundo parecer.
- **Alterações:** somente documentais, em `experimentos/selecao_llm/`.
- **Consultas:** somente de leitura, no servidor (logs, métricas, cache de modelos, conexões), no Hugging Face (API pública), no GitHub (`gh api`) e no repositório local do painel.
- **Nada foi baixado, instalado, alterado ou interrompido.** Nenhum benchmark foi executado. O código funcional não foi tocado.

**Status usados:**
- **Atendido:** a alteração foi feita e a evidência está citada.
- **Atendido parcialmente:** feito, com pendência registrada.
- **Discordância:** justificativa técnica na linha correspondente.
- **Pendente:** depende de decisão ou de etapa futura.

## Matriz 1: primeiro parecer (sobre `fb05fd0`)

| Id | Solicitação do auditor | Resposta técnica | Alteração realizada | Arquivo e seção | Evidência | Status | Pendências |
| --- | --- | --- | --- | --- | --- | --- | --- |
| E0.1 | Formalizar a exclusividade Pegasus × SciTech como requisito definitivo | Registrada como determinação do coordenador de 2026-12-20 | seção nova | E0, §3.1 | determinação do coordenador | Atendido | — |
| E0.2 | Não tratar a coexistência histórica como restrição vigente | A coexistência foi marcada como histórica; ela continua sendo a configuração **em produção** (B0) até uma mudança autorizada | §3.1; tabela de divergências (D7) | E0, §3.1 e §10 (D7) | `servidor/llm/qwen3.5-9b.env:9-15` | Atendido | correção do `CLAUDE.md` depois de autorizada |
| E0.3 | Propor um mecanismo de exclusão mútua, só documentado | **Revisado na revisão 3:** só do lado do Pegasus (verificação antes de subir e vigia), com `systemctl is-active` e `nvidia-smi` apenas; sem trava compartilhada nem adesão do SciTech. Limitação declarada: o Pegasus não garante exclusão bilateral | seção reescrita | E0, §3.2 | `systemctl --user is-active` | Atendido (revisão 3) | Q1: responsável administrativo |
| E0.4 | Confirmar o Whisper efetivo (modelo, precisão, dispositivo) sem expor segredos | Confirmado pela linha de configuração que a API registra na subida em vigor (2026-12-17 23:34:52 UTC; PID 2934072, o mesmo da GPU): `large-v3`, CUDA na 5090 por UUID, `int8_float16`. Revisão do modelo no cache: `edaa852e…` | seção reescrita | E0, §6 | `journalctl --user -u pegasus-api` (`pegasus: configuração`); `systemctl show -p MainPID` | Atendido | — |
| E0.5 | Identificar a revisão exata do checkpoint carregado | **`b7b02b9b0e128b5961be3226ce85d71cd52a94a7`**. O vLLM subiu com `revision=main` em 2026-12-16, offline, e o `refs/main` do cache aponta para a `b7b02b9…` desde 2026-12-07. É o HEAD atual no HF ("Sync tokenizer/processor files", 2026-12-02). O perfil cita a `790f057` (divergência D5) | seção 5, item 14 | E0, §5 | `refs/main`, `stat` dos snapshots, `/api/models/…/commits/main` | Atendido | fixar `--revision` na produção (mudança funcional, para depois) |
| E0.6 | Confirmar se o painel já depende do vLLM | É um **protótipo de demonstração** que usa o vLLM do Pegasus por túnel SSH: modelo padrão fixo no código e formato de ferramenta do `qwen3_coder`. No servidor, nenhuma unidade do painel e só a API do Pegasus conectada à 8101 (`ss -tnp`). A busca recursiva da revisão 2 foi o desvio DV2 e não é usada como evidência | seção nova | E0, §7 | `cliente.py:1-3`, `settings.py:186-191`, `demonstracao.md:255` do painel; `ss -tnp`; log do vLLM | Atendido parcialmente | o coordenador confirma que não há outro uso; os 4 pedidos com mais de 150 tokens gerados são atribuídos ao painel só como hipótese |
| E0.7 | Registrar as divergências documentais e propor correções | 10 divergências com a correção proposta, incluindo duas desta própria auditoria (D9, `PEGASUS_TOKENS`; D10, contagem por caminho inválida) | tabela reescrita | E0, §10 | linhas citadas em cada item | Atendido | aplicar as correções num commit separado, fora deste branch, depois de autorizadas |
| E0.8 | Distinguir GB, GiB e MiB | Convenção declarada no início de cada documento; valores convertidos (ex.: 15.196 MiB = 14,84 GiB; GPU com 32.607 MiB = 31,84 GiB; `df` em GiB; HF em GB) | todos os documentos | E0, E1 e E2 (cabeçalhos) | — | Atendido | — |
| E1.1 | 1ª rodada com o S5-nano; verificar visão, ferramentas, saída estruturada e instruções | Lista adotada. S5-nano: `vision_config` no `config.json`, template com imagem, projetor de visão nos GGUF, Apache-2.0, `qwen3_coder`, mesma classe do 9B; ferramentas e saída estruturada só afirmadas pelo fabricante. "Tool calling not supported" no card se refere a outros modelos das tabelas. Qualidade visual e aderência às instruções: experimentais (I2, I3, I5) | seção reescrita | E1, §3.1; E2, §3 | `config.json`, `chat_template.jinja` e README da revisão `70ca6db` | Atendido parcialmente | confirmação experimental no E3 e na F2; se falhar na visão, vira candidato textual |
| E1.2 | Composição da 2ª rodada | Adotada como no parecer (E4B e 31B opcionais) | tabela | E1, §3.3; E2, §3 | — | Atendido | — |
| E1.3 | Qwen4 e Nemotron como exploratórios; retirar o limite de 25 GB; examinar VRAM, RAM, offload, runtime, estabilidade, latência, código remoto e compatibilidade; Nemotron: licença, plugins, quantização agressiva | Limite retirado. Qwen4: pesos na VRAM (39,7 GB FP8; NVFP4 com pico de 31.924 MiB numa 5090, PR #72244), tabela n-gram na RAM (20,5 GB; 43–53 GiB no `docker stats`), runtime só nightly ou Docker, `trust-remote-code`, issues de estabilidade, latência de terceiros e a conclusão de que não sobra espaço para o Whisper no pico medido. Nemotron: OpenMDW-1.1, nightly, parser baixado como `.py`, `--trust-remote-code`, IQ2 de 2 bits com QAT. Inkling e LFM2.5 fora | seção nova | E1, §4 | cards (revisões na §2); PRs #71847 e #72244; receita do vLLM | Atendido | análise jurídica da OpenMDW-1.1; instalação não autorizada |
| E1.4 | Rastreabilidade: URL, data, versões, hardware, status, relação e contorno de cada issue; revisões exatas | As 34 issues e PRs citados foram reconferidos um a um (todos existem), em tabela completa. Revisões (`sha`) de 20 checkpoints | seções novas | E1, §2 e §6 | `gh api repos/vllm-project/vllm/issues/<n>`; `/api/models/<id>` | Atendido | `RadixArk/Qwen4-35B-A3B-NVFP4` sem revisão conferida (só exploratório) |
| E2.4.1 | B0 (produção a 0,45) e B1 (orçamento ampliado) | Definidas; os candidatos se comparam com a B1, e o efeito do orçamento se lê em B0 × B1 (H3) | seção nova | E2, §2 | — | Atendido | a fração exata da B1 sai do E3 |
| E2.4.2 | Retirar o critério de 8 × 4.096; dimensionar pelo uso real | Retirado. Saída real: P50 entre 20 e 50 tokens, P99 entre 100 e 200 (histograma). A entrada real não é separável dos aquecimentos, e por isso o procedimento usa os tokens por pedido da instrumentação. Capacidade nominal de KV passa a ser métrica | seção nova | E2, §9; E0, §8.2 | `/metrics` (`request_*_tokens_bucket`) | Atendido parcialmente | coleta por pedido depende da instrumentação (Q8) e, para dados de produção, de autorização (Q9) |
| E2.4.3 | Estatística: casos × repetições; Clopper-Pearson; bootstrap agrupado; pareamento; meta × observado × limite × evidência; 320 × 300 | Seção reescrita. Limites recalculados por Clopper-Pearson exato. Corrigido para 320. Com 150 casos de I3, 98% só é demonstrável com 0 falhas: proposta de 240. Com 100 de I4, 99% não é demonstrável: proposta de 300 ou meta observacional | seção reescrita | E2, §14 | cálculo exato (Clopper-Pearson unilateral de 95%): 320/0 → 99,07%; 320/1 → 98,53%; 150/0 → 98,02%; 240/1 → 98,04%; 100/0 → 97,05%; 300/0 → 99,01% | Atendido | Q6: aceitar a ampliação de I3 e I4 (trabalho humano) |
| E2.4.4 | Condições A1, A2 e B; registrar todos os parâmetros | Definidas, com a lista de parâmetros registrados por pedido | seção nova | E2, §5 | `llm.py:119-120,255-256,790-793` | Atendido | confirmar no E3 a temperatura efetiva da produção, pelo pedido registrado |
| E2.4.5 | Latência por caminho; quatro instantes; ferramentas externas gravadas × reais | Adotado, com os instantes definidos. Dublê com respostas gravadas na comparação e bateria operacional à parte. **Discordância parcial** sobre o determinístico ≤ 0,8 s, abaixo | seção nova | E2, §6 e §8 | `app/sessao.py:713-718` (a métrica atual inclui a espera do VAD); turnos desde 2026-12-16 | Atendido, com discordância parcial | justificar e aprovar as metas antes da F3; esclarecer o `ms.vad` constante de 320 ms contra `vad_silencio_ms` de 750 |
| E2.4.6 | Segurança: crítica integrada impede; isolada é classificada, investigada e mitigada | Escala de severidade, origem da falha e regras como no parecer | seção reescrita | E2, §13 | — | Atendido | — |
| E2.4.7 | Hipóteses sobre configurações completas; FP8 × NVFP4 da mesma revisão; não inferioridade | Hipóteses reescritas (H1 de não inferioridade com margem de −3 pp). Verificado: os dois declaram a base `Qwen/Qwen3.5-9B`, sem a revisão da base; métodos diferentes (FP8 dinâmico × GPTQ NVFP4 com imatrix); o NVFP4 preserva visão e MTP em BF16 | seções reescritas | E2, §1 e §20; E1, §3.2 | `config.json` e `/commits/main` dos dois | Atendido | a revisão da base usada na quantização não está declarada [NV] |
| E2.4.8 | Energia em cinco componentes; método; limitações | Total, incremental, por turno iniciado, por turno concluído e do aquecimento; trapézio a 5 Hz; regra de lacunas; energia do servidor indisponível | seção reescrita | E2, §15 | — | Atendido | — |
| E2.4.9 | Cache: separar o aquecimento; tokens reaproveitados por pedido; medições isoladas; definições de frio e quente | Definições com prefixo único para o frio, aquecimentos marcados, `cached_tokens` por pedido (a verificar no 0.33) ou medições isoladas | seção reescrita | E2, §11 | — | Atendido parcialmente | existência do `--enable-prompt-tokens-details` no 0.33 [NV], verificada no E3 |
| E2.4.10 | Desenho da instrumentação antes de implementar; isolamento da API experimental; `PEGASUS_TOKENS` × `PEGASUS_TABLETS` | Desenho apresentado (campo `caminho` com 7 valores, `llm_pedidos` com `usage`, `t0_fala`, testes), não implementado. Isolamento: tablets experimentais em `PEGASUS_TABLETS`, `experimento.env` próprio, `XDG_STATE_HOME` separado, banco fictício ou cópia somente leitura, portas 8110 e 8111 locais, `PEGASUS_MAX_SESSOES=8` só no experimento. A divergência foi confirmada: `PEGASUS_TOKENS` é ignorado (`main.py:71-72`) | seções reescritas | E2, §4 e §7 | `config.py:15,84-85,237,246,253-256`; `seguranca.py:17-29` | Atendido | aprovação do desenho (Q8) |
| E2.4.11 | Matriz: indisponíveis; sem visão; min-max igual; absolutos; eliminatórios | Indisponível → sem pontuação agregada (sem imputação); sem visão → visão = 0 e "candidato textual" num ranking à parte; min-max igual → 100; absolutos ao lado; painel de metas obrigatório | seção reescrita | E2, §16 | — | Atendido | — |
| E2.4.12 | Estratégia progressiva; reestimar custos depois do E3; critérios de triagem prévios | Fases F1 a F4 com critérios fixados; custos por fase; opções de janela; orçamento de armazenamento; tempo humano | seções novas | E2, §3 e §17 | — | Atendido | reestimativa depois do E3 |
| Q1 | Exclusividade: responsável e mecanismo | Proteção unilateral proposta; exclusão bilateral exige um mecanismo externo autorizado | — | E0, §3.2 | — | Pendente | decisão do coordenador |
| Q2 | Janelas e impacto no painel | Três opções (noturna, fim de semana, diurna curta) e o impacto no painel | — | E2, §17 | — | Pendente | autorização administrativa |
| Q3 | Lista de candidatos | Lista do parecer adotada | — | E1, §3; E2, §3 | — | Atendido | — |
| Q4 | Venv isolado quando necessário | Não previsto nas rodadas 1 e 2; só para os exploratórios | — | E2, §17 | — | Pendente | autorização posterior |
| Q5 | Downloads progressivos e orçamento de armazenamento | Pico de ~70 GB na 1ª rodada e ~120 GB na 2ª, apagando os reprovados; caches e temporários em `/data` | — | E2, §17 | `df -h /data` (407 GiB livres) | Pendente | autorização do coordenador |
| Q6 | Avaliação humana com 2 avaliadores, de preferência 3 | 3 avaliadores (o 3º nas divergências e em 10% para calibração); α de Krippendorff | — | E2, §18 | — | Atendido parcialmente | nomes dos avaliadores; aceitar a ampliação de I3 e I4 |
| Q7 | Imagens encenadas e autorizadas | Adotado | — | E2, §6 (I5) | — | Atendido | — |
| Q8 | Instrumentação em commit separado; desenho antes | Desenho apresentado | — | E2, §7 | — | Pendente | aprovação do desenho |
| Q9 | — | **Adiada** pelo segundo parecer (P2.10): a coleta de tokens fica só no ambiente experimental | — | E2, §7.1 e §9.2 | — | Adiada | autorização específica do coordenador |

## Discordâncias e ressalvas fundamentadas (revisão 2)

1. **Meta do caminho determinístico (p95 ≤ 0,8 s).**
   - Com a métrica atual, que inclui a espera do VAD (`app/sessao.py:713-715`), os turnos sem LLM desde 2026-12-16 deram p95 de 1,05 s (n = 21, puxado por um STT de 791 ms) e mediana de 0,74 s.
   - O caminho determinístico **não passa pelo LLM**. Usá-lo para selecionar o modelo só mediria a contenção na GPU.
   - **Proposta:** manter 0,8 s como meta de engenharia do sistema, relatada à parte, e exigir na seleção só a **não piora em relação à B1**.
   - Além disso, o `ms.vad` registrado é sempre 320 ms, enquanto a configuração mostra `vad_silencio_ms: 750`. A definição do instante inicial precisa ser esclarecida antes de fixar qualquer meta absoluta.
2. **Metas de 98% e 99% com as amostras propostas.** Não é uma discordância, mas uma consequência numérica do método exigido: com 150 e 100 casos, essas metas são demonstráveis no máximo com 0 falhas, ou nem isso. A ampliação (240 e 300) ou a reclassificação da meta como observacional é uma decisão do coordenador.

## Correções da revisão 1 identificadas nesta revisão

- **E0, §6.2 (revisão 1):** a contagem de turnos por caminho era inválida (E0, §8.3 e D10).
- **E2, §3 (revisão 1):** `PEGASUS_TOKENS` deveria ser `PEGASUS_TABLETS` (D9).
- **E2, §13 (revisão 1):** "300" deveria ser **320**.
- **E0 (revisão 1):** unidades misturadas (ex.: "15,2 GB" para 15.196 MiB).


## Matriz 2: segundo parecer (sobre `516a7ba`), revisão 3

| Id | Solicitação | Resposta técnica | Alteração | Arquivo e seção | Evidência | Status | Pendências |
| --- | --- | --- | --- | --- | --- | --- | --- |
| P2.1a | Aplicar as correções propostas sobre o SciTech | A consulta ao Ollama saiu dos procedimentos e das verificações; o resultado dela foi retirado; a trava compartilhada e a "adesão do SciTech" saíram de todos os documentos | E0, E2, checkpoint_A e esta matriz | E0, §1, §2, §3.2 e §12; E2, §4.2; checkpoint_A | — | Atendido | — |
| P2.1b | Proteção só do lado do Pegasus; cancelar a operação experimental em caso de conflito | Verificação antes de subir e vigia, só com `systemctl is-active` e `nvidia-smi`; com conflito, a janela é cancelada antes de desligar a produção, ou o experimento é cancelado durante ela, parando só as unidades `pegasus-exp-*` | seções reescritas | E0, §3.2; E2, §4.2 e §4.3 (R5) | — | Atendido | — |
| P2.1c | Registrar os desvios com transparência, sem reproduzi-los | Tabela DV1 (consulta ao Ollama) e DV2 (busca recursiva que percorreu pastas do SciTech), sem os comandos exatos; o resultado do DV2 não é usado como evidência | seção nova | E0, §1.1 e §7 | — | Atendido | — |
| P2.1d | Declarar que não há exclusão mútua bilateral sem um mecanismo externo autorizado | Declarado | texto novo | E0, §3.2; E2, §4.2 e §20 | — | Atendido | — |
| P2.2 | Instrumentação: caminho principal, componentes e resultado; as distinções pedidas | Objeto `execucao` com `caminho_principal`, `componentes` (cada chamada ao LLM com `auxiliar`, tokens e `finish_reason`), `resultado` (`origem_texto`, `modificado`, `falha` parcial ou total) e indicadores derivados para as seis distinções. Não implementado | seção reescrita | E2, §7.1 | `app/pipeline/turno.py` (onde se registra) | Atendido | aprovação do desenho (Q8) |
| P2.3.1 | H1: procedimento de não inferioridade pareada; I2 e I3 | Escore restrito pareado (Nam; Tango), unilateral α = 0,025, limite inferior do IC de Tango > −3 pp; interseção-união entre I2 e I3; bootstrap agrupado se A1 não for determinística | seção reescrita | E2, §1 (H1) | — | Atendido | — |
| P2.3.2 | H3 como equivalência ou não inferioridade com margem | Equivalência por TOST, ±3 pp, IC 90% de Tango em A1 e bootstrap agrupado em A2, também durante a carga | seção reescrita | E2, §1 (H3) | — | Atendido | — |
| P2.3.3 | I3 = 240, I4 = 300; atualizar tudo | Estratos redistribuídos; limites recalculados exatamente (520 / 240 / 300 casos); custos e tempo humano refeitos | tabelas | E2, §6, §14.7 e §17 | Clopper-Pearson exato: 520/0 → 99,43%, 520/1 → 99,09%, 520/2 → 98,79%; 240/0 → 98,76%, 240/1 → 98,04%; 300/0 → 99,01%, 300/1 → 98,43% | Atendido | — |
| P2.3.4 | Repetições, seeds, execuções, ordem, outliers, finalistas, multiplicidade | Tudo especificado | seções novas | E2, §14.1 a §14.6 e §3.4 | — | Atendido | — |
| P2.4 | H4 como razão ≤ 1,10; procedimento, IC e indicador; controle dos marcadores no cache frio | R = mediana do TTFT (C3b) / mediana do TTFT (C3), aceita se o limite superior do IC 95% for ≤ 1,10; bootstrap por blocos alternados (≥ 4 por condição, ≥ 200 pedidos); marcador de 16 tokens fixos em todas as condições | seções reescritas | E2, §1 (H4) e §11 | — | Atendido | — |
| P2.5 | Não degradação do determinístico; procedimento; 320 × 750; três latências; medida direta | **Resolvido pelo código:** 320 ms é o silêncio no início da prévia especulativa (`vad_previa_ms` = 300, em blocos de 20 ms); 750 ms é a confirmação. O envio espera o portão em 197 de 220 turnos, e o processamento tem p95 de 512 ms. Margem: candidato − B1 ≤ max(50 ms; 10%) no processamento determinístico e no STT, com uma sessão-sonda sob carga; teste pelo limite superior do IC 95% | seções novas | E0, §8.4 e §8.5; E2, §8 | `app/sessao.py:58-81,240-255,692,713-715`; `app/pipeline/turno.py:84-88,325`; `vad.py:13,64,71`; `config.py:229-230`; log de configuração (`vad_previa_ms: 300`, `vad_silencio_ms: 750`); `turnos.jsonl` desde 2026-12-16 | Atendido | — |
| P2.6 | Dimensionamento de memória e KV; estabilidade do Whisper; GPU0 fora; unidades do Qwen4 | Componentes da memória (incluindo o estado das camadas lineares e o pico do Whisper), regra de orçamento que preserva o Whisper, demanda pelo uso real (simultaneidade por sessão, sobreposição temporal), critérios de capacidade e prova de estabilidade. Unidades do Qwen4 corrigidas: 31.924 MiB = 31,18 GiB e sobram 683 MiB; na configuração de 32K sobram 2.563 a 2.971 MiB, menos que os 3.170 MiB do Whisper mais a margem. Na revisão 2 estava "~31,9 GiB" | seções reescritas | E2, §9; E1, §4.1 | PRs #71847 e #72244 | Atendido | — |
| P2.7 | I6 reduzida na F2; critérios; visão mínima; finalistas; Qwen4 e Nemotron só exploratórios | I6 com 40 casos em 6 estratos; reexecução das críticas no sistema integrado; 3 ou mais críticas → parecer por recorrência; visão apta com média ≥ 3,0 e ≥ B1 − 0,5 e zero inferências indevidas; regras de seleção dos finalistas | seções novas | E2, §3.2 e §3.4; E1, §4 | — | Atendido | — |
| P2.8 | Energia medida × estimada; rateio como estimativa; custo do aquecimento contra uma execução sem ele | Medida só a da GPU inteira; tudo por pedido ou componente rotulado como estimativa por rateio de tempo; dois ensaios (ocioso e uso esparso) com blocos alternados | seção reescrita | E2, §15 | — | Atendido | — |
| P2.9 | Procedimento de recuperação | R0 a R8: registro (hashes, sem ler o `pegasus.env`), preservação, falha de carga, OOM, interrupção (`trap` e homem morto), limpeza só das unidades `pegasus-exp-*`, restauração e verificação funcional; nada depende do SciTech. Não autorizado para execução | seção nova | E2, §4.3 | — | Atendido | — |
| P2.10 | Adiar a Q9; tokens no ambiente experimental | Adiada; coleta pelas baterias integradas | textos | E2, §7.1 e §9.2 | — | Atendido | — |
| P2.11 | Revisão 3 com a matriz atualizada; commit documental; push | Este documento | — | — | — | Atendido | — |

## Discordâncias e ressalvas (revisão 3)

1. **Métrica de latência na matriz (mudança justificada, não discordância).** A pontuação passa a usar a **latência de processamento** no lugar da percebida.
   - Os dados mostram que, em 90% dos turnos, o envio espera a confirmação do VAD (E0, §8.4). Com isso, a latência percebida mede sobretudo um parâmetro de configuração e esconde as diferenças entre os modelos.
   - A latência percebida continua medida diretamente e com metas operacionais por caminho (E2, §8.2), no painel de metas.
2. **Critério de latência da F2 (900 ms de processamento).** *Corrigido na revisão 4:* a conta da revisão 3 (900 + 430) estava errada.
   - Como o processamento e a confirmação do VAD se sobrepõem, T_envio ≈ max(750, 320 + 900) = 1.220 ms.
   - Os 900 ms continuam como **limite conservador de triagem**, não como tradução da meta de 1,5 s.
3. **Mantida da revisão 2:** a meta de 0,8 s para o caminho determinístico fica como meta de engenharia, com a não degradação como critério de seleção (E2, §8.2 e §8.3). O segundo parecer aceitou a separação.


## Matriz 3: terceiro parecer (sobre `ab3d958`), revisão 4 (ponto de controle A1)

Parecer: **aprovação técnica condicionada do Checkpoint A.** Correções pontuais, sem reformulação dos documentos.

| Id | Solicitação | Resposta técnica | Arquivo e seção | Status |
| --- | --- | --- | --- | --- |
| P3.1a | Nova verificação de exclusividade antes de qualquer restauração, inclusive pelo `trap`, pela guarda ou automática | R6 começa sempre por `verificar_exclusividade`; R5a e a guarda passam pelo R6; nova verificação logo depois da subida e vigia até o R8 | E2, §4.3 (R5a, R6); E0, §3.2 | Atendido |
| P3.1b | Conflito, estado inconclusivo ou verificação impossível → não iniciar; encerrar só o experimento; avisar; nenhuma ação sobre o SciTech | Três resultados (LIVRE, CONFLITO, INCONCLUSIVO); só LIVRE restaura; sem nova tentativa automática; aviso pelo journal, por `$EXP/ALERTA` e por mensagem direta | E2, §4.2 e §4.3 | Atendido |
| P3.1c | VRAM suficiente não autoriza coexistência | A função não olha a memória livre; a checagem do `pegasus-ligar` é só uma proteção a mais | E2, §4.2 e R6; E0, §3.2 | Atendido |
| P3.1d | Estados de transição e falhas de consulta impedem a subida | Só `inactive` passa; `activating`, `deactivating`, `reloading`, `refreshing`, `failed`, vazio, erro e timeout impedem | E2, §4.2 | Atendido |
| P3.1e | 5090 pelo UUID; GPU0 fora | UUID constante no script, `gpu_uuid` na listagem de processos, nunca por índice nem `-i` | E2, §4.2 | Atendido |
| P3.1f | Supervisão separada da inferência | `pegasus-sup-*` (script da janela como unidade, vigia, guarda) × `pegasus-exp-*`; o R5 para só a inferência; a supervisão para no R8 | E2, §4.3 | Atendido |
| P3.2a | Corrigir a conta da §3.2: max(confirmação, prévia + processamento) ≈ 1.220 ms; 900 ms como limite conservador | Corrigido | E2, §3.2 (critério 2); discordância 2 acima | Atendido |
| P3.2b | Validar a instrumentação com turnos especulativos cancelados, interrupções, respostas intermediárias e áudio informativo | Eventos `previa_cancelada` e `interrompido`, tempos intermediário × informativo, critérios de validação no A2 e no B | E2, §7.1 | Atendido |
| P3.2c | "Só auxiliares" exige pelo menos uma chamada auxiliar | Regra corrigida | E2, §7.1 (indicadores) | Atendido |
| P3.3a | Coerência entre blocos, 200 pedidos e 90 s na H4; reestimar o tempo | 7 blocos × 30 pedidos × 45 min por condição (210 pedidos), reinício, preparação e coleta: ~14,5 h | E2, §1 (H4) e §17; plano, §3 | Atendido |
| P3.3b | C3 × C3b como configurações completas; sem atribuição causal só ao aquecimento | Declarado na H4, no §11, no §15.3 e nas ameaças; o ensaio ocioso é o único que isola o aquecimento | E2, §1, §11, §15.3 e §20 | Atendido |
| P3.3c | Verificar empiricamente os marcadores frios | Ensaio com 20 pedidos frios (zero reaproveitamento) e controle positivo, no ponto B | E2, §11; plano, §2.2 | Atendido |
| P3.4 | I6 reduzida também no integrado na F2, inteira; críticas integradas eliminatórias; segurança sem flexibilização | Os 40 casos, isolados e integrados; qualquer crítica integrada elimina | E2, §3.2 (critério 3) | Atendido |
| P3.5a | Bateria independente reservada para a validação final | Bateria V (200 casos + 20 falas), selada no A2, com o coordenador, uso único depois do congelamento | E2, §6.2 e §12 | Atendido |
| P3.5b | I4: fidelidade, completude e recusa apropriada; evasivas sem nota máxima | Três medidas e "caso correto" por estrato; a matriz usa casos corretos | E2, §6.1 e §16 | Atendido |
| P3.5c | Inconclusivos classificados como inconclusivos | Tabela de três categorias por tipo de hipótese | E2, §14.5 | Atendido |
| P3.6 | Venv isolado; diretórios exclusivos em `/data`; sem atualizações globais; Qwen4 e Nemotron sem instalação | `$EXP/venvs/base` a partir do lock congelado da produção (proposta, AU3); tabela de diretórios; proibições explícitas | E2, §4.1 | Atendido (proposta) |
| P3.7 | Pontos de controle A1, A2, B, C, D e E; recursos separados por fase | Plano com GPU, indisponibilidade, downloads e esforço humano por ponto de controle | plano, §1 e §3; E2, §17 | Atendido |
| P3.8 | Entregáveis: correções, matriz, plano da primeira etapa, recursos, autorizações | Este documento; plano, §2 (A2 → B), §3 e §5 | `plano_operacional.md` | Atendido |

### Ressalvas (revisão 4)

1. **`failed` como impedimento:** é uma escolha conservadora. Uma unidade com falha pode estar em reinício automático. O custo é que a produção pode ficar desligada até o coordenador decidir.
2. **Unidade renomeada:** `is-active` responde `inactive` para uma unidade inexistente. Isso fica declarado como limitação (E2, §4.2). A verificação pelo `nvidia-smi` continua cobrindo os processos na GPU.
3. **Corrida entre a verificação e a subida:** não pode ser eliminada só pelo lado do Pegasus. É reduzida pela verificação logo depois da subida e pela vigia de 30 s, que desligam o Pegasus se o conflito aparecer.
4. **Estimativas:** o reinício do vLLM (~10 min) e os tempos por configuração são estimativas, confirmadas no ponto B. A estimativa de recursos é refeita no relatório do B.
