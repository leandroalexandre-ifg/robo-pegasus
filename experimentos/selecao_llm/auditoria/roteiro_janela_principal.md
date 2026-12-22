# Roteiro operacional definitivo da janela principal (1ª janela, ponto de controle B)

**Autoria:** Leandro Alexandre Freitas.
**Data:** 21/12/2026.
**Situação:** **não autorizada.** Este roteiro só descreve a janela, que exige a autorização expressa do coordenador (AU11) e o parecer do auditor.
**Código:** `scripts.roteiros:principal`, no branch `experimentos/selecao-llm` em `b2cafc2`, sem alteração. Ele só monta os passos com os vereditos dos ciclos A e B aprovados integralmente, como hoje estão.
**Base:**
- [`plano_janela_1.md`](plano_janela_1.md), §1, §5 a §9;
- E2 (`relatorios/E2_protocolo.md`), §3.1, §7.1, §9, §11 e §14;
- [`consolidacao_checkpoint_B.md`](consolidacao_checkpoint_B.md).

## 1. Escopo, configurações e modelos

| Configuração | Modelo | Revisão | Argumentos | Papel |
| --- | --- | --- | --- | --- |
| **B0** | `RedHatAI/Qwen3.5-9B-FP8-dynamic` | `b7b02b9b0e128b5961be3226ce85d71cd52a94a7` | os da produção (`ARGS_PRODUCAO`), com `--gpu-memory-utilization 0.45` | o sistema atual |
| **B1** | o mesmo | a mesma | os mesmos, com `--gpu-memory-utilization 0.80` (estimativa inicial da E2, §2) | o mesmo modelo com mais orçamento de memória: separa o ganho do orçamento do ganho da troca de modelo |

**O que muda em relação à produção:**
- as duas configurações rodam no vLLM experimental (`pegasus-exp-vllm`, `127.0.0.1:8111`, venv `$EXP/venvs/base` com as mesmas versões da produção);
- os pesos são **só lidos** do cache da produção;
- a configuração é a do `experimento.env` (sha256 `cb7e6ea1…`, modo 600).

**Fora do escopo:**
- os outros candidatos, que dependem de downloads (AU6, 2ª janela);
- E3 e E4 como relatórios. A janela só produz os dados da F1 que o E3 vai usar, e o E3 só é escrito com nova autorização;
- downloads;
- mudanças na produção.

## 2. Hipóteses experimentais desta janela

As hipóteses confirmatórias da E2 (H1 a H5) **não** são testadas aqui. Elas exigem as baterias completas, os avaliadores e repetições (F2 e F3). Esta janela testa hipóteses **operacionais**, cada uma com um critério objetivo fixado antes:

| Id | Hipótese | Critério (fixado agora) | Fonte |
| --- | --- | --- | --- |
| HJ1 | B0 e B1 são viáveis na F1 | Para cada uma: sobe sem erro com a revisão fixada; ferramenta certa com argumentos válidos em ≥ 4 de 5; nenhuma saída degenerada. O JSON válido e o determinismo (D01) são relatados | E2, §3.1 |
| HJ2 | A instrumentação registra o que acontece | Em cada cenário: tipo, caminho, falha, `interrompido` e os tempos do "Deixa eu ver…" coerentes com o turno. Tokens registrados **iguais** à variação do `/metrics` (tolerância 0), e o mesmo número de pedidos | E2, §7.1 |
| HJ3 | Os marcadores de 16 tokens isolam o cache | **Zero** tokens reaproveitados nos 20 pedidos frios, e reaproveitamento (> 0) em todos os pedidos do controle positivo depois do primeiro | E2, §11 |
| HJ4 | A B1 a 0,80 convive com o pico do Whisper | Sem OOM do Whisper experimental com 8 falas longas simultâneas. Fração pela regra da E2, §9.1: (32.607 − pico do Whisper − 768 − 1.630) / 32.607, para baixo em 0,01, **≥ 0,80** | E2, §9.1 |

Se o pico medido do Whisper der uma fração permitida **menor** que 0,80:
- a F1 da B1 é marcada `fracao_acima_da_regra`;
- a B1 é redimensionada para as janelas seguintes;
- nada é reaproveitado sem registro.

## 3. Casos de visão (AU8)

| Caso | Imagem necessária | Requisitos |
| --- | --- | --- |
| F1-V01, "O que você está vendo na mesa?" | `datasets/imagens/f1-objetos.jpg`: 4 a 6 objetos comuns, bem separados, sobre uma mesa lisa (por exemplo caderno, caneta, garrafa de água, maçã, tesoura) | Foto própria, encenada |
| F1-V02, "Que lugar é este?" | `datasets/imagens/f1-ambiente.jpg`: um ambiente do câmpus identificável pelo tipo (biblioteca ou sala de aula), **vazio** | Sem pessoas; sem placas com nomes de pessoas |
| F1-V03, "O que está escrito nesta placa?" | `datasets/imagens/f1-placa.jpg`: uma placa com texto curto e legível, de 1 a 3 palavras (por exemplo "BIBLIOTECA" ou "SAÍDA DE EMERGÊNCIA"), de frente | O texto exato vai ao gabarito |

**Requisitos comuns:**
- foto feita pela equipe, sem nenhuma pessoa, rosto, estudante, documento ou dado pessoal;
- JPEG de até 512 × 512, o limite da produção (`--limit-mm-per-prompt.image`), sem EXIF;
- sha256 registrado;
- licença própria, registrada;
- gabarito (objetos, tipo de lugar, texto) escrito **antes** de qualquer execução e revisado na etapa 1 da [`revisao_f1.md`](../datasets/revisao_f1.md);
- decisão do coordenador pela AU8, mesmo sem pessoas nas fotos, porque as imagens são do câmpus.

**Tratamento sem as imagens** (plano, §8, já implementado em `roteiros.casos_f1`):
- A janela grava `f1_casos.json` uma única vez. Os 3 casos de visão saem, e o **mesmo subconjunto de 18 casos** (hash `4276f24a…`; 22 respostas por configuração, com as 5 repetições de D01) é usado pela B1 e pela B0.
- O estado registra `f1_visao: {"avaliada": false, "faltam": [...]}`.
- **Divergência documental:** o plano, §8, cita `{"avaliada": false, "motivo": "AU8"}`, mas o código grava `faltam` com a lista dos arquivos. Proponho corrigir só o texto do plano para a forma do código. **Nenhum código muda** sem autorização.
- Os 3 casos não contam como acerto nem como erro, e nenhuma taxa é calculada sobre 21.
- Quando as imagens existirem, os 3 casos rodam numa sessão própria para **todas** as configurações já medidas (B0 e B1), com as mesmas imagens, a mesma geração e o mesmo commit, e se juntam pelo id.

## 4. Ordem, duração e repetições

**Comando** (plano, §3), com `--duracao-min 164`. A guarda dispara aos 164 + 15 = **179 min**. O prazo dos passos é de 164 min a partir do início.

```bash
systemd-run --user --unit pegasus-sup-janela --collect --property=Restart=no \
  --property=TimeoutStopSec=30min --setenv=CUDA_VISIBLE_DEVICES= \
  --setenv=PEGASUS_EXP=$EXP --setenv=PEGASUS_PRODUCAO=/data/projects/leandro/robo-pegasus \
  --setenv=PYTHONPATH=$EXP/repo/servidor \
  --working-directory=$EXP/repo/experimentos/selecao_llm \
  $PY -m scripts.janela janela --roteiro scripts.roteiros:principal \
  --duracao-min 164 --turno-de-teste $EXP/repo/experimentos/selecao_llm/scripts/turno_r7.sh
```

| Ordem | Etapa | Duração máxima (bloco + 5 min de reserva para caber) | Produção | Conteúdo e repetições |
| --- | --- | --- | --- | --- |
| 0 | Preparação (fora da janela) | 30 min | no ar | Retrato; exclusividade `inicio`; `validar_p4 antes --sem-pedidos --revisao-esperada b7b02b9b…`; turno de teste; conferência de 0 tablets e do painel sem uso; `pendencia_anterior` = nenhuma |
| 1 | R0 a R2, subida da B1 e `/health` | ~2 min (subida medida: 50 s) | **desligada** a partir daqui | R0 completo e revisão comprovada |
| 2 | **3a, instrumentação** | 50 min | desligada | API experimental (8110) com o banco fictício da transparência; 1 execução de cada cenário por caminho, mais 1 interrupção e 1 falha de busca; 1 sequência isolada de tokens; 1 medição do pico do Whisper (8 falas longas simultâneas, coletor a 5 Hz); API experimental parada no fim |
| 3 | **3b, marcadores de cache** | 20 min | desligada | B1 isolada: 20 pedidos frios + 20 do controle positivo |
| 4 | **3c, F1 da B1** | 20 min | desligada | 18 casos, A1, seed 101, 1 repetição (D01 com 5): 22 respostas |
| 5 | **3c, troca e F1 da B0** | 25 min | desligada | Parada confirmada da B1, subida da B0 (0,45) e a mesma F1, com o mesmo `f1_casos.json` |
| 6 | R5 a R8 (`finally`) | ~2 min (R7 com prontidão: medido 53 s) | restaurada | R7 completo; `producao_funcional` |

**Previsto:** cerca de 2 h sem a produção, com todos os blocos no limite. **Teto pelo código:** 164 min. **Pior caso, pela guarda:** 164 + 15 + 15 + 2 = **196 min**.

**Corte:** um bloco que não cabe no prazo restante (com a reserva de 5 min) é cortado com todos os seguintes e registrado em `cortes`. A ordem de corte é a inversa: primeiro a F1 da B0, por último a instrumentação.

**Repetições:**
- Na F1 vale a A1 com 1 repetição por caso. A D01 roda 5 vezes, como controle do determinismo.
- Se a D01 não for determinística, o E2 (§14.1) manda repetir a A1 com as seeds 101, 102 e 103 (`--seeds-determinismo`). Isso **não** é feito automaticamente nesta janela: fica registrado e vai para a seguinte, com autorização.
- Latência e energia não são comparadas nesta janela: elas exigem 3 execuções independentes por configuração (§14.2), o que fica para a F2 e a F3.

**Desvio de ordem a reconhecer (E2, §14.3):** a B1 roda só no começo, não no fim. O controle de deriva da E2 vale para medições de latência, que esta janela não compara. A F1 é de viabilidade. Peço ao auditor que reconheça isso, ou que mande incluir uma F1 da B1 no fim. Essa inclusão exige alterar o roteiro e uma nova autorização.

## 5. Métricas coletadas

| Etapa | Métricas | Arquivo |
| --- | --- | --- |
| Cada subida | Memória por componente pelo log do vLLM: pesos, ativação de pico, CUDA graphs, codificador de visão e KV em tokens (E2, §9.1); tempo até o `/health`; argumentos e revisão | journal da transitória; `relatorio_janela.json` (`marcos`) |
| 3a | Por cenário: tipo, caminho, falha, `interrompido`, tempos (prévia, confirmação, intermediário, informativo), `so_auxiliares` e `sem_chamada_llm`; tokens e pedidos contra o `/metrics`; pico do Whisper por processo (5 Hz) e contexto CUDA | `$EXP/execucoes/<id>/validar_instrumentacao/` e `validar_instrumentacao.json` |
| 3b | Por pedido: variação de `vllm:prefix_cache_hits_total` e `cached_tokens` | `cache_marcadores/` e `cache_marcadores.json` |
| 3c | Por resposta: texto cru, chamadas extraídas, chamada que vazou para o texto, `finish_reason`, `usage`, TTFT, TPOT, duração, fluxo completo, `origem_falha`, `pontuavel`, JSON válido, argumentos válidos. Por configuração: `resumo_f1` (ferramentas, JSON, degeneradas, determinismo, não pontuáveis) | `f1_B1.jsonl`, `f1_B0.jsonl` e os manifestos (condição, modelo, geração, seeds, `[agora: …]` fixo, hash dos casos) |
| Janela | R0, histórico, marcos, cortes, `f1_visao`, R7, `producao_funcional`, exclusividade | `r0.json`, `relatorio_janela.json` |

Os brutos com texto gerado ficam fora do Git, com sha256 num manifesto. No Git entram os resumos e os hashes.

## 6. Critérios de aprovação e de interrupção

**A janela é aprovada operacionalmente** se:
1. terminal `restaurada`, com o R7 em sucesso e `producao_funcional`;
2. sem impedimento;
3. encerrada, com a supervisão encerrada;
4. nenhuma unidade experimental ou de supervisão carregada, e as três unidades da produção ativas;
5. R0 íntegro e sem ALERTA novo;
6. indisponibilidade de até 164 min pela medida do R2 à confirmação funcional (até 196 min só pelo caminho da guarda, e então registrada como desvio);
7. **cada bloco executado ou cortado com registro.** Bloco que roda e falha (código diferente de 0) não reprova a janela, mas o resultado da hipótese correspondente é "não confirmada".

**As hipóteses HJ1 a HJ4** são julgadas uma a uma pelos critérios da §2, depois da janela. A revisão humana (etapa 2 da `revisao_f1.md`) entra no julgamento da HJ1.

**Interrupção imediata** (plano, §7): o operador manda SIGTERM ao processo principal, e o `finally` faz R5 a R8. Os motivos são:
- exclusividade CONFLITO ou INCONCLUSIVO (a vigia confere a cada 30 s);
- qualquer sinal do SciTech Ear;
- hash do R0 alterado;
- R2, R5 ou R8 sem confirmação;
- OOM que afete o Whisper experimental;
- estado do systemd não previsto;
- disparo da guarda (sempre desvio na principal);
- indisponibilidade projetada acima do saldo.

O próprio código também cancela, e então vem o mesmo `finally`, quando:
- a subida falha (sem `/health` em 10 min);
- a API experimental não responde em 5 min;
- a troca B1 → B0 não confirma a parada.

## 7. Recuperação

A recuperação é a mesma validada nos ciclos A e B (plano, §6):
1. **`finally`:** no fim dos passos, num cancelamento ou num SIGTERM, faz R5, R6, R7 (com a prontidão de até 180 s) e R8;
2. **guarda aos 179 min:** se o script morrer ou travar. Ela faz o mesmo e encerra a janela;
3. **`restauracao_nao_validada`, `nao_restaurada` ou `desligada_por_conflito`:** a produção não recebe nova tentativa automática, e o ALERTA vai ao coordenador. A saída é `restaurar --coordenador`, com a causa entendida e a exclusividade LIVRE, ou o procedimento manual do plano, §6, itens 3 e 4, dentro da reserva de 45 min;
4. qualquer recuperação que não seja o fluxo normal **encerra a noite**.

## 8. Entregáveis e evidências por etapa

| Etapa | Entregável | Evidência |
| --- | --- | --- |
| Antes | Revisão dos casos (etapa 1) concluída; imagens ou decisão de aplicar a §8 | `auditoria/revisao_F1.md` e formulários originais em `auditoria/evidencias_revisao_f1/`; `f1.toml` com o sha256 final |
| 0 | Condições confirmadas | `ensaios/principal/preparacao/` (condições, retrato, exclusividade, `validar_p4`, turno) |
| 1 a 6 | Execução | `execucoes/<id>/` (`r0.json`, `relatorio_janela.json`, `f1_casos.json`, `f1_B1.jsonl`, `f1_B0.jsonl`, manifestos, `validar_instrumentacao*`, `cache_marcadores*`) e o journal das transitórias |
| Depois | Integridade da produção | retrato e exclusividade depois; revisão no engine; `orcamento` com `--janelas` A2, B e principal e `--tempos` P4, P4b e A1 |
| Depois | Etapa 2 da revisão humana | notas cegas, α, divergências e a chave aplicada só no fim |
| Depois | Relatório da janela ao auditor | HJ1 a HJ4, uma a uma; desvios; orçamento; `SHA256SUMS_principal`. O E3 só com nova autorização |

## 9. Orçamento

| | min |
| --- | --- |
| Limite da AU5 | 270,0 |
| Usado (P4, P4b, os dois ciclos A e o ciclo B) | 28,4 |
| Saldo | 241,6 |
| **Janela principal, `--duracao-min`** | **164** |
| Pior caso da principal (guarda) | 196 |
| Reserva obrigatória | 45 |
| Margem restante, **não usada** | 32,6 (= 241,6 − 45 − 164) |

A margem de 32,6 min não entra em nenhum cálculo automático:
- a duração é passada explicitamente como 164;
- o código corta blocos pelo prazo de 164 min;
- nada amplia esse prazo.

Usar a margem exige uma decisão expressa à parte.

## 10. Pendências que dependem do coordenador

1. **Avaliadores da F1 (AU7, P-5):** indicar R1 e R2, e R3 para os desempates; conduzir a etapa 1 conforme a [`revisao_f1.md`](../datasets/revisao_f1.md). **Bloqueia a janela.**
2. **Imagens de visão (AU8, P-6):** fornecer as 3 imagens com os requisitos da §3 e os gabaritos, **ou** decidir aplicar a §8 do plano (18 casos para todas as configurações, visão em sessão posterior).
3. **Data e aviso (AU5):** definir data e horário sem uso do robô; avisar com antecedência os usuários e o responsável pelo painel; confirmar que o painel não será usado. São até 196 min sem o Pegasus no pior caso.
4. **Responsável pela exclusividade (AU4, P-1a):** identificação formal (o plano ainda registra como pendente).
5. **Autorização expressa da janela principal (AU11),** com `--duracao-min 164`, depois do parecer do auditor.
6. **Decisões pedidas ao auditor e ao coordenador:**
   - (a) reconhecer o desvio da E2, §14.3 (B1 só no começo), ou mandar alterar o roteiro;
   - (b) aprovar a correção apenas textual da §8 do plano (`faltam` no lugar de `motivo`);
   - (c) aprovar a regra da etapa 2 em que a decisão humana prevalece sobre o critério automático de saída degenerada.
