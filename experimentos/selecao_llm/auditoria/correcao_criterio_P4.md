# Correção do critério `sem_erros_novos` e preparação da 2ª tentativa da P4

**Autoria:** Leandro Alexandre Freitas.
**Data:** 2026-12-21. **Referência:** parecer da 1ª execução da P4 (commit `05b49de`).
**Situação:** correção implementada e testada. A 2ª execução da P4 **não foi feita** e aguarda autorização expressa. A produção não foi alterada; só a `main` do GitHub recebeu o fast-forward autorizado.

## 1. Resultado da 1ª execução preservado

O veredito da 1ª execução continua `rollback_reprovado` (código 2). Nenhum arquivo dela foi alterado: `evidencias_ensaios/P4/manutencao/`, as somas em `SHA256SUMS_P4_manutencao` e o [`relatorio_P4.md`](relatorio_P4.md). A reanálise da §4 foi gravada à parte.

## 2. Critério corrigido (item 2 do parecer)

Implementação no `scripts/manutencao_p4.py`; especificação no [`procedimento_P4.md`](procedimento_P4.md), revisão 4, §5, item 6.

| Exigência do parecer | Implementação |
| --- | --- |
| Registros novos identificados sem ambiguidade, de preferência pelo cursor do journal | O `registrar` grava o `__CURSOR` da última entrada do `pegasus-llm` e da `pegasus-api` (`cursores`). A validação lê com `--after-cursor` e `-o json`: cada linha vem com data e hora em microssegundos, InvocationID, PID e o próprio cursor. Cursor ausente ou journal ilegível reprova |
| Correspondência exata da mensagem | `fullmatch` de `<data hora,ms> ERROR pegasus.saude: LLM fora do ar; tablets em desconectado`, com o prefixo no formato do logging da API. A mensagem dentro de outra, ou com um caractere a mais, não passa |
| Execução correta da API | InvocationID e MainPID da API iguais aos do registro original |
| Durante uma interrupção comandada pelo executor | Entre um `*_parada` e o `*_restaurada` seguinte de `tempos_p4.txt`, lidos em UTC, com 1 s de tolerância porque os marcos têm resolução de segundo |
| No máximo uma por interrupção | A segunda reprova (`segunda ocorrência na mesma interrupção`) |
| Recuperação registrada | Linha `INFO pegasus.saude: LLM de volta; tablets liberados` da mesma execução e do mesmo processo, depois da queda e dentro da mesma interrupção |
| Qualquer outro erro reprova | Toda linha `ERROR`/`Traceback`/`CRITICAL` nova que não cumpra as cinco condições vai para `nao_tolerados`, com o motivo |
| Registrar as ocorrências toleradas sem alterar os logs | As toleradas vão para `tolerados` na verificação, com cursor, data e hora, execução e PID. O journal só é lido |

**EngineDeadError (item 3).** Antes de cada `stop`, o executor grava o InvocationID e o MainPID do vLLM e, quando a parada se confirma, o intervalo dela (`encerramentos.jsonl`). As linhas de erro de uma execução encerrada são **não bloqueantes** só quando, ao mesmo tempo:
- caem no intervalo dessa parada pedida;
- vêm todas do processo HTTP parado (`(APIServer pid=<MainPID>) ERROR`);
- formam a assinatura do encerramento (`AsyncLLM output_handler failed` e `EngineDeadError`).

Elas ficam listadas em `nao_bloqueantes`. Não há exceção genérica: o mesmo `EngineDeadError` reprova se aparecer na operação normal, antes da parada, ou na execução nova. Também reprovam uma linha de uma execução que o executor não parou e um erro sem a assinatura dentro da parada.

**Correção paralela, necessária para o critério:** o `_t` do `conferir_ciclo` lê o marco como hora local, o que basta para as diferenças de tempo que ele calcula. Para comparar com os instantes do journal, o executor passou a ter o seu `_t` em UTC. O `conferir_ciclo` não mudou.

## 3. Testes

| Caso exigido | Testes |
| --- | --- |
| Evento válido | `test_queda_valida_e_tolerada_e_listada`, `test_uma_queda_por_interrupcao_nas_duas_interrupcoes`, `test_p4_real_com_queda_da_api_e_engine_dead_e_aprovada_e_registra_tudo` (de ponta a ponta, aprovado e com tudo listado) |
| Duplicado | `test_outros_casos_da_api_nao_sao_tolerados[0]` |
| Fora da janela | `[1]` (operação normal) |
| Sem recuperação | `[2]` (sem a linha de volta), `[3]` (volta depois da interrupção), `test_queda_sem_volta_na_mesma_interrupcao_reprova_de_ponta_a_ponta` |
| Outra execução ou outro processo | `[4]`, `[5]` |
| Outros erros | `[6]` (quase igual), `[7]` (mensagem dentro de outra), `[8]` (outro logger), `[9]` (Traceback), `[10]` (CRITICAL), `test_p4_com_outro_erro_na_api_continua_reprovando` (de ponta a ponta: P4 e rollback reprovados) |
| EngineDeadError | `test_engine_dead_na_parada_pedida_e_nao_bloqueante`, `test_engine_dead_fora_das_condicoes_reprova` (operação normal, execução nova, execução sem parada registrada, outro erro na parada, linha de outro processo) |
| Desconhecido | `test_sem_cursor_ou_journal_ilegivel_reprova` |
| Dados reais da 1ª execução | `test_reanalise_da_1a_execucao_sobre_as_evidencias_reais` |

O simulador do journal reproduz o comportamento real do monitor de saúde: um aviso de queda por transição e um de volta. Os 27 testes da manutenção que já existiam passaram sem mudança de expectativa. A manutenção tem agora 51 testes. Suíte completa no servidor: **351 testes passando** no commit `95007d2`, ruff limpo (`evidencias_ensaios/correcao_criterio_P4/`). Ensaio passivo no journal real: o `registrar` grava os dois cursores (checkout `5b190bc`, exclusividade LIVRE), e a leitura por `--after-cursor` devolve, a partir de um cursor anterior à 1ª execução, exatamente as 2 quedas e as 2 voltas da API (`leitura_por_cursor_real.txt`).

## 4. Reanálise da 1ª execução com o critério corrigido

O journal da janela da 1ª execução (`journalctl -o json`, de 23:05 a 23:13 UTC, só do `pegasus-api` e do `pegasus-llm`) foi gravado em `evidencias_ensaios/P4/reanalise_criterio/`. A 1ª execução não gravou cursores, então as linhas novas são as posteriores ao registro original. As paradas pedidas foram reconstruídas dos registros (InvocationID e MainPID antes de cada parada) e dos marcos de tempo com a duração medida de cada parada.

| Etapa | `sem_erros_novos` corrigido | API | vLLM encerrado |
| --- | --- | --- | --- |
| P4 | **passa** | 1 tolerada (23:09:59, interrupção 0, volta às 23:11:09) | 8 linhas não bloqueantes: o `EngineDeadError` do PID 2828499 às 23:09:52, dentro da parada pedida |
| Rollback | **passa** | 2 toleradas (interrupções 0 e 1; volta às 23:11:09 e às 23:12:01) | as mesmas 8; a parada do PID 3000051 não gravou erro |

Com o critério corrigido, a P4 e o rollback teriam passado nas 17 verificações de estado. **O veredito histórico não muda** (`reanalise.json` diz isso). O `EngineDeadError` fica classificado como não bloqueante:
- **Associação à parada intencional confirmada:**
  - aconteceu no mesmo segundo do `systemctl stop`;
  - veio do processo que estava sendo parado;
  - aquela execução tinha 0 erros às 23:05, no registro original.
- **Sem impacto operacional:**
  - 0 tablets conectados;
  - a API viu a queda e a volta;
  - os 4 testes funcionais passaram nas duas etapas;
  - o painel foi confirmado pelo coordenador.

## 5. Histórico git (item 4 do parecer)

- **Árvores:** `5b190bc^{tree}` = `05558ce^{tree}` = `b9f13d6f4c7bc30e51fad47e412d9e17c26f8379`, idênticas (`git diff --stat` vazio).
- **`main`:** sincronizada por **fast-forward** de `05558ce` para `5b190bce3d092c01caa9b3e1c4a25cb573723bca` (`git push origin 5b190bc:refs/heads/main`), sem force-push, reset nem rebase. O histórico da 1ª tentativa (`23feeb4` e `5b190bc`) fica preservado.
- **Commits novos da 2ª tentativa**, de autoria de Leandro Alexandre Freitas:

| | Commit | Branch | Pai | Conteúdo |
| --- | --- | --- | --- | --- |
| Aplicação | `fc3c4bf8c29d1f597b2294e538a57739eb8c53df` | `manutencao/p4b-revisao-9b` | `5b190bc` | só `servidor/llm/qwen3.5-9b.env`, com `--revision b7b02b9b0e128b5961be3226ce85d71cd52a94a7`. Conteúdo idêntico ao `23feeb4` (`git diff 23feeb4 fc3c4bf` vazio) |
| Reversão | `d69aa90d6a30ccde2ff9c4bc737aed081644b542` | `manutencao/p4b-reversao` | `fc3c4bf` | árvore `b9f13d6…`, idêntica à base |

- **Executor:** `COMMIT_ORIGINAL` = `5b190bc`, `COMMIT_P4` = `fc3c4bf`, `COMMIT_REVERSAO` = `d69aa90` e as branches novas. Todas as proteções continuam:
  - conferência dos commits antes da parada (presentes, pai, branch, só o perfil, hash do perfil da reversão igual ao original);
  - `merge --ff-only` por hash;
  - prazo global com reserva;
  - exclusividade em toda a supervisão;
  - estados finais coerentes;
  - contenção.
- **Produção:** está em `5b190bc` e não foi tocada. A `main` agora coincide com ela.

## 6. O que não foi feito

- A 2ª execução da P4: aguarda autorização expressa.
- Não houve repetição de E0, E1 ou E2, ampliação do protocolo, mudança de dependências, download de modelos, Checkpoint B nem benchmarks.
- O SciTech Ear não foi tocado nem consultado.
