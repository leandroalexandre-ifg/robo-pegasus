# Relatório consolidado da manutenção P4 (fixação da revisão do 9B)

**Autoria:** Leandro Alexandre Freitas.
**Data da execução:** 21/12/2026, das 20h09 às 20h12 (Brasília). A manutenção foi antecipada por autorização do coordenador, que dispensou o aviso de 24 h. Os avisos aos responsáveis pelos tablets e pelo painel foram confirmados pelo coordenador.
**Procedimento:** [`procedimento_P4.md`](procedimento_P4.md), revisão 3, executado sem alteração de código. O executor estava no commit `9c386ac` do branch `experimentos/selecao-llm`.
**Evidências:** [`evidencias_ensaios/P4/manutencao/`](evidencias_ensaios/P4/manutencao/), com somas em `SHA256SUMS_P4_manutencao`.

## 1. Resultado

**A P4 não foi aprovada: a manutenção terminou em rollback.** O estado final é `rollback_reprovado`, código 2. A produção está na configuração original, no ar, com o painel confirmado.

| | P4 (`23feeb4`) | Rollback (`5b190bc`) |
| --- | --- | --- |
| Verificações de estado | 16 de 17 | 16 de 17 |
| Testes funcionais (texto, ferramenta, visão, turno pela API) | 4 de 4 | 4 de 4 |
| Única reprovação | `sem_erros_novos`: 1 linha nova na API | `sem_erros_novos`: mais 1 linha nova na API |
| Painel | não chegou a ser perguntado (a P4 reprovou antes) | **funcionando**, confirmado pelo coordenador às 20h18 (`painel_rollback.json`) |

**Causa da reprovação: o evento esperado do monitor de saúde da API.** Quando o vLLM para, o monitor da API (`servidor/app/saude.py`, `_mudar`) grava com nível ERROR a linha `pegasus.saude: LLM fora do ar; tablets em desconectado`. Quando o vLLM volta, grava uma linha INFO.

| Momento (UTC) | Linha |
| --- | --- |
| 23:09:59 | ERROR … LLM fora do ar (7 s depois da parada da P4) |
| 23:11:09 | INFO … LLM de volta (P4 pronta) |
| 23:11:19 | ERROR … LLM fora do ar (8 s depois da parada do rollback) |
| 23:12:01 | INFO … LLM de volta (rollback pronto) |

Toda parada do LLM produz essa linha; ela não indica falha. O critério exigia nenhuma linha ERROR nova na API e não previa esse evento. O executor cumpriu o procedimento como foi escrito: com um critério reprovado, reverteu, e não aprovou o rollback. A correção proposta está na §5.

## 2. Commits

| | Commit |
| --- | --- |
| Produção antes | `05558ce2d4eb883974521f5fb68479bf439a87c7` |
| P4 aplicada | `23feeb43c8682b140b7c74b3203ec0f05eba0021` (perfil sha256 `4918716b…`) |
| Produção depois (rollback) | `5b190bce3d092c01caa9b3e1c4a25cb573723bca`, checkout limpo; o perfil é **idêntico** ao do `05558ce` (sha256 `4bfdfbea…`, o mesmo do registro original) |
| `main` no GitHub | continua em `05558ce`; o passo 9 está suspenso (§7) |

Os dois commits foram buscados e conferidos antes da parada (`preparacao.json`): presentes localmente, pai, branch e só o perfil alterado. Depois da parada, nada usou a rede.

## 3. Revisão e configuração do vLLM

**Revisão comprovadamente carregada durante a P4:** `b7b02b9b0e128b5961be3226ce85d71cd52a94a7`.
- O engine registrou `revision=b7b02b9b…, tokenizer_revision=b7b02b9b…`.
- A prova (`revisao_modelo`) é `comprovada: true`, pela fonte `args_revision`.
- `/v1/models` mostrou o mesmo id, `RedHatAI/Qwen3.5-9B-FP8-dynamic`.

**Argumentos efetivos do vLLM na P4** (linha `non-default args` da execução):
- `model` e `model_tag`: `RedHatAI/Qwen3.5-9B-FP8-dynamic`;
- `revision`: `b7b02b9b0e128b5961be3226ce85d71cd52a94a7`;
- `host` 127.0.0.1, `port` 8101;
- `max_model_len` 8192, `max_num_seqs` 8, `max_num_batched_tokens` 2048;
- `gpu_memory_utilization` 0.45, `prefix_match_unit` 16;
- `enable_auto_tool_choice` true, `tool_call_parser` `qwen3_coder`;
- `limit_mm_per_prompt`: image 4 de 512×512, video 0;
- `mm_processor_kwargs`: size, longest_edge 262144;
- `mm_processor_cache_gb` 1.0.

**Diferença para o original:** só `revision`. **Rollback:** argumentos idênticos ao original, engine `main/main`.

**Revisão original:** continua **não comprovada**. Ela foi carregada pelo nome (`revision=main`). O `refs/main` aponta para `b7b02b9b`, o que indica esse snapshot sem prová-lo. Com o rollback, a produção voltou a essa mesma situação.

## 4. Medições

**Tempos** (marcos em `tempos_p4.txt`; relógio monotônico no executor):

| Etapa | Medido | Limite |
| --- | --- | --- |
| Parada da produção (P4) | 0,9 s | 100 s |
| Subida da P4 até o `/health` | 75,9 s | 120 s (fase de 170 s; folga final de 93,1 s) |
| P4 sem LLM (`producao_parada` → `producao_restaurada`) | 77 s | 170 s |
| Validação da P4 com o LLM no ar | ~2 s | — |
| Parada no rollback | 0,5 s | 100 s |
| Subida do rollback até o `/health` | 50,6 s | 120 s (reserva de 430 s; folga final de 378,7 s) |
| Rollback sem LLM (`rollback_parada` → `rollback_restaurada`) | 51 s | 430 s |
| **Indisponibilidade total** | **2,13 min** | meta de 10 min |

A subida da P4 (75,9 s) ficou acima do máximo histórico até o `/health` (70 s), mas dentro do limite. Orçamento recalculado (`orcamento.json`): 2,1 min usados, saldo de 267,9 min, e os ciclos A e B cabem com a reserva de 45 min.

**VRAM na 5090** (MiB, por unidade; tolerância de ±5%):

| | Original | P4 | Rollback | Fim (nvidia-smi) |
| --- | --- | --- | --- | --- |
| `pegasus-llm` (vLLM) | 15196 | 14736 (−3,0%) | 14718 (−3,1%) | 14830 |
| `pegasus-api` (Whisper) | 2402 | 2402 | 2402 | 2402 |
| Cache KV (tokens) | 15.701 | 16.042 (+2,2%) | 15.701 | — |

**Erros:**
- Execução nova do LLM: 0, tanto na P4 quanto no rollback.
- API: as 2 linhas da §1, nenhuma outra.
- **Observação:** a execução **encerrada** do vLLM original (PID 2828499, no ar desde 16/12) gravou, no instante da parada (23:09:52), um `ERROR … AsyncLLM output_handler failed` com `EngineDeadError`. O EngineCore terminou antes do servidor HTTP. A parada da P4, às 23:11:11, não gravou nada parecido. O critério atual examina só a execução nova, por isso essa linha não entrou na reprovação. Fica registrada aqui para o auditor (§6).

**Unidades:**
- `pegasus-api` (MainPID 2934072) e `pegasus-busca` (2816844) ficaram com o **mesmo processo e a mesma execução** do começo ao fim, com `NRestarts=0`.
- `pegasus-llm`: 2828499 → 3000051 (P4) → 3001724 (rollback), `NRestarts=0` em cada uma.
- Ninguém usou `pegasus-ligar` nem `pegasus-status`.

## 5. Proposta de correção do critério `sem_erros_novos` (não implementada)

**Hoje:**
- o número de linhas `ERROR|Traceback|CRITICAL` da execução da API precisa ser igual ao do registro original;
- a execução nova do LLM precisa ter 0 linhas.

**Proposta:** a parte do LLM fica como está. Na parte da API, as linhas novas passam a ser **lidas uma a uma, com data e hora** (`journalctl -o short-iso` da execução atual da API), em vez de contadas. Uma linha nova só é tolerada se **todas** as condições abaixo forem verdadeiras:

1. **Texto exato:** a mensagem é exatamente `pegasus.saude: LLM fora do ar; tablets em desconectado`. A comparação é por igualdade da mensagem, não por trecho nem por expressão ampla; nenhuma linha `Traceback` ou `CRITICAL` é tolerada.
2. **Dentro de uma interrupção deste executor:** o instante cai entre um `*_parada` e o `*_restaurada` seguinte de `tempos_p4.txt`.
3. **No máximo uma por interrupção.**
4. **Com a volta registrada:** na mesma interrupção existe a linha INFO `pegasus.saude: LLM de volta; tablets liberados`, até o `*_restaurada` (com 1 s de tolerância, porque o marco tem resolução de segundo).

Qualquer outra linha nova, ou uma desta fora dessas condições, continua reprovando. As linhas toleradas vão para a verificação, listadas uma a uma no campo `tolerados`, e nunca são descartadas em silêncio. Nada muda nas outras 16 verificações, nos testes funcionais nem no painel.

Aplicada aos registros desta manutenção, a proposta toleraria exatamente as 2 linhas da §1 (23:09:59 em [23:09:52, 23:11:09], com volta às 23:11:09; 23:11:19 em [23:11:11, 23:12:02], com volta às 23:12:01). Com isso, a P4 e o rollback passariam nas 17 verificações.

**Fora da proposta, para decisão do auditor:** a linha de encerramento do vLLM antigo (§4) está numa execução que o critério não examina. A proposta não a tolera nem passa a examiná-la. Se o auditor quiser cobrir essa execução, deve dizer se um `EngineDeadError` no instante da parada pedida é aceitável.

## 6. Exclusividade e SciTech Ear

- **Consultas:** 46 em modo `restauracao` (`exclusividade.jsonl`), de 23:09:52 a 23:12:04, **todas LIVRE**. Foram feitas antes da manutenção e, nas duas trocas, antes de parar, antes de subir, em 27 consultas da espera do `/health`, logo depois da subida, na espera da API, antes de cada teste funcional e depois deles.
- **Espera do painel:** não houve, porque as duas validações reprovaram antes. O painel foi testado pelo coordenador depois, com o LLM no ar.
- **GPU 5090:** durante toda a operação, só processos do `pegasus-llm` e da `pegasus-api`. Nenhuma contenção foi necessária.
- **SciTech Ear:** só as verificações passivas autorizadas (`systemctl is-active` das unidades identificadas e `nvidia-smi`, dentro da exclusividade). Nenhum serviço, arquivo, log, API ou processo do SciTech foi tocado ou consultado.

## 7. Desvios, limitações e riscos residuais

**Desvios:**
- Data antecipada, de 23/12 22h para 21/12 20h09, com autorização expressa do coordenador e dispensa do aviso de 24 h.
- Antes do `aplicar`, a verificação de que não havia outro processo de manutenção, feita com `pgrep -f`, encontrou a própria linha de comando: duas tentativas de início foram recusadas sem nenhuma ação. Na terceira, com filtro só de processos Python, ela iniciou normalmente, como processo único. Nenhum comando de aplicação ou reversão rodou em paralelo.
- A confirmação do painel foi gravada depois do fim do `aplicar` (`painel_rollback.json`, 23:18:43 UTC). Por isso não altera o `estado.json`, que continua `rollback_reprovado`.
- O `validar_p4 depois` (passo 8) não rodou, porque só se aplica com a P4 no ar.
- O passo 9 (`git push` do commit da produção para a `main`) está **suspenso** até o parecer. Hoje a produção está em `5b190bc`, com conteúdo idêntico ao da `main` (`05558ce`) e 2 commits à frente dela no histórico.

**Limitações:**
- O critério `sem_erros_novos` (§5) não previa um evento inevitável. Enquanto não for corrigido, nenhuma troca do LLM pode ser aprovada.
- A subida da P4 levou 75,9 s, acima do máximo histórico (70 s), mas ainda com 44 s de margem para o limite de 120 s.

**Riscos residuais:**
1. **A revisão continua sem fixação na produção.** O vLLM pode resolver `main` para outro snapshot se o cache mudar. Isso está mitigado pelo modo offline da produção, mas não comprovado.
2. **A `main` diverge do checkout no histórico,** não no conteúdo. Um `git pull` futuro na produção exige que a `main` receba o `5b190bc` (fast-forward) ou que o checkout volte ao `05558ce`.
3. **A linha `EngineDeadError` no encerramento do vLLM antigo** (§4) foi observada uma vez, sem efeito visível. A parada da P4 não a repetiu.

## 8. Recomendação sobre o Checkpoint B

**Não iniciar o Checkpoint B agora.** Antes dele:
1. o auditor decide sobre a correção do critério (§5), que depois é implementada com testes;
2. com nova autorização, a P4 é tentada de novo, com o mesmo procedimento.

Os ciclos A e B pressupõem a revisão fixada (condição da P4). O orçamento comporta a nova tentativa: 2,1 min usados, 267,9 min de saldo.

Enquanto isso, a produção fica como está, sem nenhuma alteração, até o parecer.
