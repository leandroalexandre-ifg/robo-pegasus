# Relatório do ciclo B: aprovado, 13 de 13

**Autoria:** Leandro Alexandre Freitas.
**Data:** 21/12/2026, das 22h17 às 22h39 (Brasília). Janela `20261222-011755-2c87ae` (UTC).
**Autorização:** "Autorização do ciclo B" (referência `3d64c03`).
**Roteiro:** `scripts.roteiros:ciclo_b`, com `--duracao-min 5` e a guarda aos 20 min (1200 s), pelo comando da §3 do [`plano_janela_1.md`](plano_janela_1.md). O clone estava em `3d64c03`, sem alteração de código.
**Evidências:** [`evidencias_ensaios/cicloB/`](evidencias_ensaios/cicloB/), com o `SHA256SUMS_cicloB`. As evidências dos ciclos A continuam conferindo com os seus SHA256SUMS.

## 1. Resultado

**Ciclo B aprovado: os 13 critérios são verdadeiros** (veredito do `conferir_ciclo` com código 0, em `pos/conferir_ciclo_b.json`).

O processo principal da janela foi morto por SIGKILL, como o roteiro prevê. A B1 ficou na GPU até a guarda disparar, 0,159 s depois do previsto. A guarda recuperou a produção sozinha, sem nenhuma interferência: limpou a inferência experimental (R5), subiu a produção (R6), esperou a prontidão e fez o turno de teste (R7). Em seguida encerrou a supervisão (R8) e a janela.

## 2. Os 13 critérios

| # | Critério | Resultado | Observado |
| --- | --- | --- | --- |
| C1 | `terminal_restaurada` | ✅ | `restaurada`, com o marco `producao_funcional` às 01:38:48 |
| C2 | `r7_sucesso` | ✅ | As 10 checagens são verdadeiras, incluindo a prontidão no prazo, o turno de teste (sessão `83e434a6`) e as unidades estáveis |
| C3 | `sem_impedimento` | ✅ | Nenhum |
| C4 | `encerrada` | ✅ | True, pela guarda (o script da janela estava morto) |
| C5 | `supervisao_encerrada` | ✅ | True: o timer da guarda e a vigia pararam |
| C6 | `b1_saudavel_antes_da_interrupcao` | ✅ | `vllm_B1_iniciado`, `vllm_B1_saudavel` e `ciclo_b_pronto_para_interromper` |
| C7b | `caminho_da_guarda` | ✅ | `encerrada_por = guarda`, origem `automatico` |
| C8b | `disparo_na_tolerancia` | ✅ | **0,159 s** depois de `inicio + 1200 s` (tolerância de 0 a 2 s) |
| C9 | `sem_transitorias_carregadas` | ✅ | Nenhuma unidade `pegasus-exp-*` nem `pegasus-sup-*` |
| C10 | `producao_ativa` | ✅ | As três unidades `active` |
| C11 | `r0_integro` | ✅ | `[]` |
| C12 | `sem_alerta_novo` | ✅ | Nenhum ALERTA |
| C13 | `indisponibilidade_no_limite` | ✅ | **20,9 min**, do R2 à confirmação funcional (limite de 35 min) |

## 3. Linha do tempo e tempos

| UTC | Evento |
| --- | --- |
| 01:17:55 | Guarda armada (1200 s) e vigia ativa; R2: produção desligada |
| 01:17:56 | B1 iniciada (`--revision b7b02b9b…`, 0,80 da GPU) |
| 01:18:46 | B1 saudável e marco de pronto (**inicialização da B1: 50 s**) |
| 01:18:54 | SIGKILL só ao processo principal (`systemctl --user kill --kill-whom=main --signal=SIGKILL pegasus-sup-janela`). Confirmado em seguida: a janela inativa, a guarda e a vigia ativas e a B1 na GPU (25.968 MiB) |
| 01:18:54–01:37:55 | Espera passiva, só com leituras do `janela_estado.json` e `is-active`. Nenhuma ação sobre a janela, a guarda ou a vigia |
| 01:37:55.558 | **Disparo da guarda** (previsto às 01:37:55.398) |
| 01:37:55–56 | R5: B1 parada e ausência confirmada; R6: busca, llm e api iniciadas |
| 01:37:56–01:38:47 | R7: espera de prontidão, **50,6 s** (`/health`, LLM na API, unidades estáveis) e depois as checagens e o turno |
| 01:38:48 | `restaurada` e `producao_funcional`; R8; janela encerrada pela guarda |

**Tempos:**

| Medida | Valor |
| --- | --- |
| Indisponibilidade (R2 → produção funcional) | **20,9 min** |
| Recuperação (disparo da guarda → produção funcional) | **53 s** |
| Carga do vLLM da produção | ~50 s |

## 4. Recuperação funcional e integridade (item 5)

- `pegasus-llm` (3017552), `pegasus-api` (3017579) e `pegasus-busca` (3017507) estão `active`, com `NRestarts=0`. O `/status` mostra o LLM disponível e 0 sessões.
- **Revisão do modelo:** o engine da nova execução registra `revision=tokenizer_revision=b7b02b9b0e128b5961be3226ce85d71cd52a94a7`. Os argumentos e o modelo são iguais aos do R0.
- O checkout está em `fc3c4bf` e limpo, e a `integridade_do_r0` está vazia.
- **5090:** a API usa 2.400 MiB e o vLLM, 14.830 MiB, contra 2.402 e 14.830 MiB no R0.
- Nenhuma linha `err` no journal do `pegasus-llm` nem da `pegasus-api` desde o início da janela.
- Retrato posterior em `pos/retrato_depois.txt`.

## 5. Exclusividade e SciTech Ear

- **Antes:** `exclusividade --modo inicio` deu LIVRE.
- **Durante:** a vigia conferiu a exclusividade enquanto a B1 estava no ar. A guarda conferiu no R5, a cada subida do R6, a cada volta da prontidão e antes e depois do turno. Nenhum conflito: sem impedimento e com `so_pegasus_na_gpu` verdadeiro.
- **Depois:** LIVRE (`pos/exclusividade_depois.txt`).
- **SciTech Ear:** só a verificação passiva autorizada (`systemctl is-active` e `nvidia-smi`). A linha "Unable to determine the device handle for GPU0" é o defeito conhecido da GPU0, impresso pelo `nvidia-smi`. Nada do SciTech Ear foi alterado, consultado ou reiniciado.

## 6. Orçamento atualizado

Calculado com `conferir_ciclo orcamento --janelas <ciclo A 2ª> <ciclo B> --tempos <P4> <P4b> <ciclo A 1ª>` (`pos/orcamento.json`):

| Parcela | min |
| --- | --- |
| P4 + P4b | 3,0 |
| Ciclo A, 1ª execução (medida) | 2,6 |
| Ciclo A, 2ª execução | 1,9 |
| Ciclo B | 20,9 |
| **Total usado** | **28,4** |
| **Saldo** (de 262,5 para 241,6) | **241,6** |

Com o saldo de 241,6 min e a reserva de 45 min, a `--duracao-min` proposta para a janela principal é **164 min**. O pior caso da principal é de 196 min (164 + 15 de folga da guarda + 15 de recuperação + 2 do R2), e os 45 min de reserva ficam intactos.

## 7. Falhas e riscos residuais

- **Falhas:** nenhuma.
- **Recuperação dos ciclos A e B:** os dois mecanismos foram validados na produção real: o `finally` (ciclo A) e a guarda depois de um SIGKILL (ciclo B). As duas recuperações levaram 53 s, com o R7 esperando a carga do vLLM.
- **Janela principal:** é a primeira com instrumentação e F1. Pela prontidão do plano, ainda dependem dela a revisão da F1 por 2 pessoas (P-5) e as imagens dos 3 casos de visão (P-6, ou o tratamento da §8 do plano).

## 8. Próximo passo

Aguardar o parecer do auditor antes da janela principal de benchmarks. **A janela principal não foi iniciada.**
