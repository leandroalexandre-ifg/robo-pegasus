# Relatório do ciclo A, 2ª execução (R7 corrigido): aprovado, 12 de 12

**Autoria:** Leandro Alexandre Freitas.
**Data:** 21/12/2026, das 21h46 às 21h49 (Brasília). Janela `20261222-004654-c5f671` (UTC).
**Autorização:** "Repetição do ciclo A" (referências `ebb45e6` e `5070494`).
**Roteiro:** `scripts.roteiros:ciclo_a` com `--duracao-min 20` (a guarda age aos 35 min), comando da §3 do [`plano_janela_1.md`](plano_janela_1.md). Clone em `5070494`, com o R7 de `ebb45e6`; nenhuma alteração de código.
**Evidências:** a pasta [`evidencias_ensaios/cicloA2/`](evidencias_ensaios/cicloA2/), separada da 1ª execução, com `SHA256SUMS_cicloA2`. A 1ª execução (`cicloA/`, [`relatorio_cicloA.md`](relatorio_cicloA.md)) continua intacta: o `SHA256SUMS_cicloA` confere.

## 1. Resultado

**Ciclo A aprovado, com todos os 12 critérios verdadeiros** no veredito do `conferir_ciclo` (`pos/conferir_ciclo_a.json`, código de saída 0). A produção foi restaurada pelo `finally` depois do SIGTERM. A restauração só foi declarada depois de a produção ficar pronta e de o R7 passar inteiro.

## 2. Os 12 critérios

| # | Critério | Resultado | Observado |
| --- | --- | --- | --- |
| C1 | `terminal_restaurada` | ✅ | `restaurada`, gravado com o marco `producao_funcional` às 00:48:48 |
| C2 | `r7_sucesso` | ✅ | as 10 checagens verdadeiras: `pronta_no_prazo`, `unidades_ativas`, `llm_disponivel`, `mesmos_args`, `mesmo_modelo`, `mesmo_r0`, `so_pegasus_na_gpu`, `memoria_ate_5pct`, `turno_de_teste` (sessão `e7b08136`) e `unidades_estaveis` |
| C3 | `sem_impedimento` | ✅ | nenhum |
| C4 | `encerrada` | ✅ | True |
| C5 | `supervisao_encerrada` | ✅ | True: guarda e vigia paradas |
| C6 | `b1_saudavel_antes_da_interrupcao` | ✅ | `vllm_B1_iniciado`, `vllm_B1_saudavel`, `ciclo_a_pronto_para_interromper` |
| C7a | `caminho_do_sinal` | ✅ | `interrompida: sinal`, sem `encerrada_por` |
| C9 | `sem_transitorias_carregadas` | ✅ | nenhuma |
| C10 | `producao_ativa` | ✅ | as três unidades `active` |
| C11 | `r0_integro` | ✅ | `[]` |
| C12 | `sem_alerta_novo` | ✅ | nenhum ALERTA (o `$EXP/ALERTA` não existe) |
| C13 | `indisponibilidade_no_limite` | ✅ | **1,9 min**, do R2 à confirmação funcional (limite de 25 min) |

## 3. Prontidão antes do turno de teste (item 2)

A espera do R7 durou **50,6 s**, com 11 consultas ao `/health`, cada uma com `--max-time 5` (`historico` e `prontidao`). Tudo isto foi confirmado **antes** do turno de teste:
- o `/health` do vLLM respondeu 200;
- a API mostrou `llm.disponivel` true;
- as unidades estavam estáveis, todas `active`, com o mesmo MainPID e `NRestarts=0` desde a subida: busca 3013094, llm 3013141, api 3013190.

Depois do turno, a estabilidade foi conferida de novo (`unidades_estaveis` true).

## 4. Linha do tempo e tempos

| UTC | Evento |
| --- | --- |
| 00:46:54 | guarda (2100 s) e vigia ativas; R2: produção desligada |
| 00:46:55 | B1 iniciada (`--revision b7b02b9b…`, 0,80 da GPU, porta 8111) |
| 00:47:45 | B1 saudável e marco de pronto (**inicialização da B1: 50 s**); na 5090, só a B1 (25.968 MiB) |
| 00:47:55 | SIGTERM (`systemctl --user kill --kill-whom=main --signal=SIGTERM pegasus-sup-janela`) |
| 00:47:55–56 | R5: B1 parada, ausência confirmada; R6: busca, llm e api iniciadas |
| 00:47:56–00:48:46 | R7: espera de prontidão (50,6 s) |
| 00:48:48 | checagens e turno de teste ok; terminal `restaurada` e `producao_funcional` |
| 00:48:52 | supervisão encerrada; o script terminou |

**Tempos:**
- indisponibilidade: **1,9 min** (114 s, do R2 à confirmação funcional);
- recuperação, do SIGTERM à produção funcional: **53 s**;
- carga do vLLM da produção: ~50 s.

Na 1ª execução, a medida era de 1,7 min "até o terminal", mas a produção levou 2,6 min reais para funcionar. Agora a medida é a da produção funcionando.

## 5. Integridade da produção restaurada

- `pegasus-llm` (3013141), `pegasus-api` (3013190) e `pegasus-busca` (3013094) estão `active`, com `NRestarts=0`.
- `/status` com o LLM disponível e 0 sessões.
- O engine da nova execução registra `revision=tokenizer_revision=b7b02b9b0e128b5961be3226ce85d71cd52a94a7`. Argumentos e modelo são iguais aos do R0 (checagens do R7).
- Checkout em `fc3c4bf`, limpo; `integridade_do_r0` vazia.
- **5090:** API com 2.400 MiB e vLLM com 14.830 MiB, contra 2.402 e 14.830 no R0.
- **Journal:** nenhuma linha de prioridade `err` no `pegasus-llm` nem na `pegasus-api` desde o início da janela.
- O retrato depois do ciclo está em `pos/retrato_depois.txt`.

## 6. Exclusividade e SciTech Ear

Verificações de exclusividade, todas sem conflito:
- **antes:** `exclusividade --modo inicio` LIVRE (`preparacao/exclusividade_inicio.txt`);
- **durante:** o script conferiu a exclusividade em cada etapa: antes do R2, no experimento, no R5, a cada subida do R6, a cada volta da espera do R7 e antes e depois do turno;
- **depois:** LIVRE (`pos/exclusividade_depois.txt`).

Nenhum conflito apareceu: sem impedimento e com `so_pegasus_na_gpu` true.

Do SciTech Ear, só a verificação passiva autorizada (`systemctl is-active` e `nvidia-smi`, dentro do módulo de exclusividade). Nada foi alterado, consultado ou reiniciado.

## 7. Orçamento atualizado

`conferir_ciclo orcamento --janelas 20261222-004654-c5f671 --tempos` (P4, P4b e a 1ª execução do ciclo A), em `pos/orcamento.json`:

| Parcela | min |
| --- | --- |
| P4 + P4b | 3,0 |
| 1ª execução do ciclo A (medida) | 2,6 |
| 2ª execução do ciclo A | 1,9 |
| **Total usado** | **7,5** |
| **Saldo** (de 264,4 para 262,5) | **262,5** |

O ciclo B (pior caso de 35 min) cabe com a reserva de 45 min. A `--duracao-min` proposta para a janela principal passa a 185.

## 8. Falhas e riscos residuais

- **Falhas:** nenhuma.
- **Ciclo B ainda não testado:** a mesma recuperação, agora pelo caminho da guarda depois de um SIGKILL, só será exercitada no ciclo B. A B1 fica na GPU até a guarda agir.
- **Espera do R7:** a recuperação real usou 50,6 s dos 180 s da espera. A margem cobre uma carga até ~3,5 vezes mais lenta.

## 9. Próximo passo

Aguardar o parecer do auditor antes do ciclo B. O código também exige isso: o `roteiros:ciclo_b` só monta os passos se o veredito mais recente do ciclo A estiver aprovado integralmente, como agora está. **O ciclo B não foi iniciado.**
