# Consolidação do ponto de controle B: P4, ciclo A e ciclo B

**Autoria:** Leandro Alexandre Freitas.
**Data:** 21/12/2026.
**Pedido:** parecer do auditor sobre o ciclo B (item 1).
**Restrições desta etapa:** só documentos, leituras e conferências. Nenhuma inferência na GPU, nenhuma alteração de código ou da produção, e o SciTech Ear intocado.

## 1. Resultado consolidado

| Intervenção | Data e hora (BRT) | Resultado | Sem a produção | Relatório |
| --- | --- | --- | --- | --- |
| P4, 1ª tentativa | 21/12 20h09–20h12 | revertida (rollback); veredito histórico `rollback_reprovado` preservado | 2,13 min | [`relatorio_P4.md`](relatorio_P4.md) |
| Correção do critério `sem_erros_novos` | 21/12 | aprovada pelo auditor; reanálise com o critério corrigido: P4 e rollback passam | — | [`correcao_criterio_P4.md`](correcao_criterio_P4.md) |
| **P4, 2ª tentativa** | 21/12 20h41–20h52 | **aprovada** | 0,87 min | [`relatorio_P4b.md`](relatorio_P4b.md) |
| Ciclo A, 1ª execução | 21/12 21h12–21h15 | reprovado (10/12), preservado; o R7 verificou antes da carga do vLLM | 2,6 min (medidos) | [`relatorio_cicloA.md`](relatorio_cicloA.md) |
| Correção do R7 (`ebb45e6`) | 21/12 | aprovada; 365 testes | — | [`correcao_cicloA.md`](correcao_cicloA.md) |
| **Ciclo A, 2ª execução** | 21/12 21h46–21h49 | **aprovado (12/12)** | 1,9 min | [`relatorio_cicloA2.md`](relatorio_cicloA2.md) |
| **Ciclo B** | 21/12 22h17–22h39 | **aprovado (13/13)** | 20,9 min | [`relatorio_cicloB.md`](relatorio_cicloB.md) |
| **Total** | | | **28,4 min** | saldo de **241,6 min** (limite da AU5: 270) |

Os dois mecanismos de recuperação foram validados com a produção real, ambos com o R7 corrigido e a produção funcional em 53 s:
- o `finally` do script depois de um SIGTERM (ciclo A);
- a guarda depois de um SIGKILL (ciclo B).

## 2. Matriz final dos critérios de aprovação

### 2.1 P4 (procedimento rev. 4; `verificacao_p4.json`)

| Critério | P4, 1ª tentativa (no momento) | P4, 1ª (reanálise com o critério corrigido) | **P4, 2ª tentativa** |
| --- | --- | --- | --- |
| `checkout` (fc3c4bf / 23feeb4, limpo) | ✅ | ✅ | ✅ |
| `llm_env` | ✅ | ✅ | ✅ |
| `hashes_fora_do_perfil` | ✅ | ✅ | ✅ |
| `hash_do_perfil` | ✅ | ✅ | ✅ |
| `refs_dos_modelos` | ✅ | ✅ | ✅ |
| `modelo_servido` | ✅ | ✅ | ✅ |
| `argumentos_do_vllm` (só `revision` muda) | ✅ | ✅ | ✅ |
| `revisao_no_engine` (`b7b02b9b`/`b7b02b9b`) | ✅ | ✅ | ✅ |
| `revisao_comprovada` (`args_revision`) | ✅ | ✅ | ✅ |
| `kv_cache` (15.701 tokens) | ✅ | ✅ | ✅ |
| `unidades_ativas` | ✅ | ✅ | ✅ |
| `api_e_busca_preservadas` | ✅ | ✅ | ✅ |
| `llm_estavel` | ✅ | ✅ | ✅ |
| `processos_na_5090` | ✅ | ✅ | ✅ |
| `vram_por_unidade` (±5%) | ✅ | ✅ | ✅ (−0,8%) |
| `api` | ✅ | ✅ | ✅ |
| `sem_erros_novos` | ❌ (critério antigo) | ✅ (1 queda da API tolerada; 8 linhas `EngineDeadError` não bloqueantes, associadas à parada) | ✅ (1 queda tolerada; nenhum erro do vLLM) |
| Funcionais (texto, ferramenta, visão, turno pela API) | 4/4 | — | **4/4** |
| Painel orçamentário | confirmado depois do rollback | — | **confirmado** (caixa de perguntas pelo vLLM da P4) |
| Conferência final do journal (depois dos testes e do painel) | — | — | ✅ |
| **Veredito** | `rollback_reprovado` (preservado) | passaria | **`p4_aprovada`** |

### 2.2 Ciclos A e B (`conferir_ciclo`; ✅ = verdadeiro, — = não se aplica)

| # | Critério | A, 1ª execução | **A, 2ª execução** | **B** |
| --- | --- | --- | --- | --- |
| C1 | `terminal_restaurada` | ✅ (sem R7 em sucesso; o critério antigo permitia) | ✅ | ✅ |
| C2 | `r7_sucesso` | ❌ | ✅ (10 checagens) | ✅ (10 checagens) |
| C3 | `sem_impedimento` | ✅ | ✅ | ✅ |
| C4 | `encerrada` | ✅ | ✅ | ✅ (pela guarda) |
| C5 | `supervisao_encerrada` | ✅ | ✅ | ✅ |
| C6 | `b1_saudavel_antes_da_interrupcao` | ✅ | ✅ | ✅ |
| C7a | `caminho_do_sinal` | ✅ | ✅ | — |
| C7b | `caminho_da_guarda` | — | — | ✅ |
| C8b | `disparo_na_tolerancia` (0 a 2 s) | — | — | ✅ (0,159 s) |
| C9 | `sem_transitorias_carregadas` | ✅ | ✅ | ✅ |
| C10 | `producao_ativa` | ✅ | ✅ | ✅ |
| C11 | `r0_integro` | ✅ | ✅ | ✅ |
| C12 | `sem_alerta_novo` | ❌ | ✅ | ✅ |
| C13 | `indisponibilidade_no_limite` | ✅ (1,7 min pela métrica antiga; 2,6 reais) | ✅ (1,9 ≤ 25) | ✅ (20,9 ≤ 35) |
| | **Total** | **10/12, reprovado** | **12/12, aprovado** | **13/13, aprovado** |

## 3. Integridade das evidências

Conferência de 21/12/2026, no Mac (`shasum -a 256 -c`) e no servidor (`sha256sum -c`), sobre o branch em `b2cafc2`:

| Arquivo de somas | Linhas | Resultado | sha256 do arquivo de somas (16 primeiros) |
| --- | --- | --- | --- |
| `SHA256SUMS` (E0, E1) | 20 | 17 OK no Git; os 3 brutos da E1 (`gpu`, `metrics` e `processos.jsonl`), que nunca foram versionados ([`ensaios_E0_E1.md`](ensaios_E0_E1.md)), conferem **OK no servidor** (`$EXP/ensaios/E1/coleta/`) | `d828e3b7ba0904be` |
| `SHA256SUMS_E2` | 20 | OK | `cb4650dbccdaeef9` |
| `SHA256SUMS_E2R` | 16 | OK | `91deec513b6fb4e3` |
| `SHA256SUMS_B` | 10 | OK | `d8f9a3db2341519a` |
| `SHA256SUMS_preparacao_j1` | 14 | OK | `0f0eb77bfa15d183` |
| `SHA256SUMS_condicoes_p4` | 11 | OK | `5a5cec94acf147ff` |
| `SHA256SUMS_parecer_final_p4` | 3 | OK | `d96fe57abe6f66d4` |
| `SHA256SUMS_P4_manutencao` | 17 | OK | `0384b21792d0d1a4` |
| `SHA256SUMS_P4_reanalise_criterio` | 3 | OK (caminhos relativos à pasta `selecao_llm/`) | `544ac7d6683715c6` |
| `SHA256SUMS_correcao_criterio_P4` | 4 | OK | `0fbb6992fe6b2ff0` |
| `SHA256SUMS_condicoes_p4b` | 4 | OK | `15f7ac0f8e313c1b` |
| `SHA256SUMS_P4b` | 15 | OK | `97f6850dd3c27a86` |
| `SHA256SUMS_cicloA` | 14 | OK (inclui o ALERTA original, `62f671ab…`) | `341c29afa9da7e31` |
| `SHA256SUMS_correcao_cicloA` | 6 | OK | `f100218624da6d07` |
| `SHA256SUMS_cicloA2` | 13 | OK | `c2dc0c507fe40671` |
| `SHA256SUMS_cicloB` | 13 | OK | `3e935bf07a982853` |

**Vereditos no servidor** (`$EXP/execucoes/<id>/veredito_ciclo_*.json`): os três são idênticos às cópias no Git.

| Execução | sha256 |
| --- | --- |
| Ciclo A, 1ª | `8126d7cc…` |
| Ciclo A, 2ª | `1414f9c9…` |
| Ciclo B | `4c625f42…` |

**ALERTA da 1ª execução do ciclo A:** arquivado em `$EXP/alertas_arquivados/`, com a nota de resolução. O conteúdo não mudou (mesmo sha256 da cópia nas evidências).

Nenhum arquivo de evidência foi alterado depois de publicado. Cada intervenção tem uma pasta e um arquivo de somas próprios.

## 4. Transição da produção: `05558ce` → `fc3c4bf`

Pelo `git` (`rev-parse`, `log` e `diff`), sem acesso à produção além do `rev-parse` já registrado nos relatórios:

| Commit | Árvore | Conteúdo | Papel |
| --- | --- | --- | --- |
| `05558ce2d4eb…` (17/12) | `b9f13d6f…` | "Whisper large-v3 em int8_float16 na produção: documentação" | produção antes da seleção do LLM |
| `23feeb4` (21/12) | — | fixa `--revision` (P4, 1ª tentativa) | aplicado e revertido na 1ª tentativa |
| `5b190bce3d09…` (21/12) | **`b9f13d6f…`** (igual à de `05558ce`) | reverte `23feeb4` | produção depois do rollback; `git diff 05558ce 5b190bc` **vazio** |
| `fc3c4bf8c29d…` (21/12) | `85237c3a…` | fixa `--revision` (P4, 2ª tentativa), pai `5b190bc` | **produção atual e `main`** |
| `d69aa90d6a30…` | `b9f13d6f…` | reversão preparada, **não usada** | — |

**Única diferença funcional entre `05558ce` e `fc3c4bf`:** `git diff 5b190bc fc3c4bf` muda **1 arquivo**, `servidor/llm/qwen3.5-9b.env` (4 linhas a mais, 2 a menos):
1. o comentário do perfil, que citava a "revisão 790f057" e agora registra a revisão fixada `b7b02b9b…` por `--revision`;
2. `PEGASUS_LLM_ARGS`, que ganhou ao final ` --revision b7b02b9b0e128b5961be3226ce85d71cd52a94a7`. Os demais argumentos continuam idênticos.

Nada mais mudou entre `05558ce` e `fc3c4bf`:
- nem código, dependências, modelos ou outros perfis;
- nem `PEGASUS_MODELO`, o nome servido ou a fração da GPU.

Isso é o que a autorização da P4 permitia (opção a: `--revision` com o nome usado pela API). Nos dois registros, o do R0 e o da P4, a linha `non-default args` do vLLM difere **só** em `revision`.

A `main` foi levada de `5b190bc` a `fc3c4bf` por fast-forward (sem force, reset ou rebase). `05558ce` continua ancestral da `main`.

## 5. Estado atual (só leitura, depois do ciclo B)

- **Produção:** `fc3c4bf`, limpa.
- **Unidades:** `pegasus-llm` 3017552, `pegasus-api` 3017579 e `pegasus-busca` 3017507, todas `active`, com `NRestarts=0`.
- **Modelo:** revisão `b7b02b9b` no engine; VRAM igual à do R0.
- **Exclusividade:** LIVRE.
- **Ambiente experimental:** nenhuma unidade experimental ou de supervisão carregada, sem `$EXP/ALERTA` e sem pendência para uma janela nova (`pendencia_anterior` = nenhuma).
