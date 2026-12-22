# Roteiro operacional definitivo da janela principal (1ª janela, ponto de controle B)

**Autoria:** Leandro Alexandre Freitas.
**Data:** 21/12/2026; atualizado em 22/12/2026 com o parecer pré-operacional (duração de 150 min, 18 casos sem visão).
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

**Decisão (parecer pré-operacional, 22/12/2026):** a janela principal usa o subconjunto de **18 casos, sem os 3 de visão**. A visão será avaliada depois, nas mesmas configurações, com as imagens e os gabaritos revisados antes. O tratamento (plano, §8, já implementado em `roteiros.casos_f1`) é este:
- A janela grava `f1_casos.json` uma única vez. Os 3 casos de visão saem, e o **mesmo subconjunto de 18 casos** (hash `4276f24a…`; 22 respostas por configuração, com as 5 repetições de D01) é usado pela B1 e pela B0.
- O estado registra `f1_visao: {"avaliada": false, "faltam": [...]}`. O plano, §8, foi corrigido para essa forma (correção só documental, autorizada pelo auditor; o código não mudou).
- Os 3 casos não contam como acerto nem como erro, e nenhuma taxa é calculada sobre 21.
- Quando as imagens existirem, os 3 casos rodam numa sessão própria para **todas** as configurações já medidas (B0 e B1), com as mesmas imagens, a mesma geração e o mesmo commit, e se juntam pelo id.

## 4. Ordem, duração e repetições

**Comando** (plano, §3), com `--duracao-min 150`, aprovado no parecer pré-operacional de 22/12/2026, que reduziu a duração de 164 para 150 min. A guarda dispara aos 150 + 15 = **165 min**. O prazo dos passos é de 150 min a partir do início.

```bash
systemd-run --user --unit pegasus-sup-janela --collect --property=Restart=no \
  --property=TimeoutStopSec=30min --setenv=CUDA_VISIBLE_DEVICES= \
  --setenv=PEGASUS_EXP=$EXP --setenv=PEGASUS_PRODUCAO=/data/projects/leandro/robo-pegasus \
  --setenv=PYTHONPATH=$EXP/repo/servidor \
  --working-directory=$EXP/repo/experimentos/selecao_llm \
  $PY -m scripts.janela janela --roteiro scripts.roteiros:principal \
  --duracao-min 150 --turno-de-teste $EXP/repo/experimentos/selecao_llm/scripts/turno_r7.sh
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

**Previsto:** cerca de 2 h sem a produção, com todos os blocos no limite. **Teto pelo código:** 150 min. **Pior caso estimado, pela guarda:** 150 + 15 + 15 + 2 = **182 min**. É uma estimativa, não uma garantia: a recuperação de 15 min é uma hipótese (§9). Com 150 min, a janela ainda cabe sem cortes, porque precisa de cerca de 125 min.

**Corte:** um bloco que não cabe no prazo restante (com a reserva de 5 min) é cortado com todos os seguintes e registrado em `cortes`. A ordem de corte é a inversa: primeiro a F1 da B0, por último a instrumentação.

**Repetições:**
- Na F1 vale a A1 com 1 repetição por caso. A D01 roda 5 vezes, como controle do determinismo.
- Se a D01 não for determinística, o E2 (§14.1) manda repetir a A1 com as seeds 101, 102 e 103 (`--seeds-determinismo`). Isso **não** é feito automaticamente nesta janela: fica registrado e vai para a seguinte, com autorização.
- Latência e energia não são comparadas nesta janela: elas exigem 3 execuções independentes por configuração (§14.2), o que fica para a F2 e a F3.

**Desvio da E2, §14.3, aprovado excepcionalmente pelo auditor depois de `aa45e90`:** a B1 roda só no começo, porque esta janela é de validação operacional.

**Uso dos resultados.** Nenhuma conclusão comparativa definitiva de latência ou desempenho entre B0 e B1 sai desta janela. Os tempos (TTFT, TPOT, duração, subida) são **descritivos**, cada um rotulado com a posição na ordem.

**Efeitos possíveis da ordem**, registrados agora, antes da execução, e relatados com os resultados:
1. **Aquecimento e cache de prefixo.** A B1 recebe os pedidos da 3a (instrumentação, com aquecimento da API experimental) e da 3b antes da sua F1, e chega à F1 com o cache de prefixo povoado. A B0 sobe do zero, com o cache vazio. A F1 da B1 pode ter TTFT menor por isso.
2. **Ordem dentro da F1.** Os casos rodam na mesma ordem nas duas configurações, e os primeiros pedidos de cada uma pagam a compilação e o aquecimento do CUDA graph e do codificador de visão.
3. **Estado térmico e de frequência da GPU.** A B0 roda cerca de 1,5 h depois do início, com a GPU aquecida pelos blocos anteriores, enquanto a B1 roda mais perto do início.
4. **Página do sistema operacional.** A B0 sobe depois da B1 ter lido os mesmos pesos, que tendem a estar no cache de páginas. A subida da B0 pode ser mais rápida por isso, e o tempo de subida das duas não é comparável.
5. **Memória.** A 3a mede o pico do Whisper com a B1 carregada. A coexistência com a B0 (0,45) é a da produção, já conhecida, e não é medida de novo.

**Critérios que esses efeitos não alteram:** os de viabilidade da F1 (subida, ferramentas, JSON, degeneradas e determinismo **dentro** de cada configuração), porque não comparam as duas.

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
6. indisponibilidade de até 150 min pela medida do R2 à confirmação funcional. Até 182 min (estimativa) só pelo caminho da guarda, e então registrada como desvio; acima de 182 min, é desvio relatado com a causa;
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
2. **guarda aos 165 min:** se o script morrer ou travar. Ela faz o mesmo e encerra a janela;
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

## 9. Orçamento e limite superior da indisponibilidade

### 9.1 A conta do auditor (com a duração original de 164 min)

Usados 28,4 min. Pior caso com `--duracao-min 164`: 164 + 15 (folga da guarda) + 15 (recuperação) + 2 (R2) = 196 min. Somando 28,4 + 196 + 45 de reserva = **269,4 de 270 min**: sobram **0,6 min** (36 s).

### 9.2 O pior caso é uma estimativa, não um limite garantido

Análise das parcelas pelo código em `b2cafc2` e pelas medições dos ciclos:

| Parcela | Valor | Garantido pelo código? | Base |
| --- | --- | --- | --- |
| Do início da supervisão ao R2 | segundos | sim | o R2 começa logo depois da guarda armada (ciclos: 0 a 1 s). Os 2 min da fórmula cobrem o `stop` confirmado, com prazo de 120 s mais 60 s de confirmação |
| Passos do roteiro | ≤ D | **sim, enquanto os comandos respeitam os prazos** | nenhum bloco começa sem `duração + 5 min` antes do prazo; cada bloco recebe `min(duração, resta − 5 min)`; as medições são subprocessos com `timeout` (`subprocess.run` mata o processo filho); a troca e a parada da API custam alguns minutos dentro da reserva de 5 min do bloco |
| Disparo da guarda | D + 15 min (165 com D = 150) | **sim**, independente do script | timer do systemd com `AccuracySec=1s`; medido no ciclo B com 0,159 s de atraso. Ela só age se o script não chegou a um terminal |
| **Recuperação, R5 a R7, até `producao_funcional`** | **15 min (hipótese)** | **não** | não há prazo global na recuperação. Ver abaixo |

**Recuperação.**
- **Medido:** 53 s nas duas execuções reais (R5 e R6 em cerca de 1 s; R7 em 52 s, dos quais 50,6 s de prontidão).
- **Esperas projetadas, com comandos e systemd respondendo normalmente:**
  - R5, parada e confirmação do vLLM experimental: até cerca de 3 min (60 s de `stop`, 60 s de confirmação e 60 s de ausência);
  - R6: até cerca de 1 min (as unidades são `Type=simple`, e o `start` volta na hora);
  - R7: até 180 s de prontidão, 180 s de turno e cerca de 1 min de checagens.

  A soma dá **cerca de 11 min**, abaixo dos 15 min da fórmula.
- **Com cada comando no prazo máximo** (systemd travado), o código permite muito mais. Só o R6 admite 3 `start` de 600 s cada e uma espera de 600 s, cerca de 40 min.
- **Se o R7 falhar,** o terminal é `restauracao_nao_validada`. Pela regra aprovada, a indisponibilidade não termina enquanto o coordenador não confirmar a produção, e isso não tem limite no código.

**Conclusão:**
- Do pior caso (D + 32), só os D + 15 até o disparo da guarda (hoje 165 min) são limite garantido pelo mecanismo, e só enquanto os comandos respeitam os prazos.
- Os 15 min de recuperação são uma estimativa. Ela tem folga sobre as esperas projetadas (11 min) e muita folga sobre o medido (53 s), mas não é garantia.
- Os casos que a ultrapassam, como um systemd travado ou um R7 que falha, são justamente os que a reserva de 45 min e o procedimento manual do plano (§6, itens 3 e 4) existem para cobrir.

### 9.3 Redução da duração máxima (aprovada: 150 min)

| `--duracao-min` | Pior caso estimado (D + 32) | Usado + pior caso | + reserva de 45 | Margem até 270 | Recuperação que cabe sem tocar a reserva |
| --- | --- | --- | --- | --- | --- |
| 164 (planejado antes) | 196 | 224,4 | 269,4 | 0,6 | 15,6 min |
| 159 | 191 | 219,4 | 264,4 | 5,6 | 20,6 min |
| 154 | 186 | 214,4 | 259,4 | 10,6 | 25,6 min |
| **150 (recomendado)** | **182** | **210,4** | **255,4** | **14,6** | **29,6 min** |
| 140 | 172 | 200,4 | 245,4 | 24,6 | 39,6 min |

**A janela cabe sem cortes com qualquer D ≥ cerca de 125 min.** Os blocos somam até 115 min, mais cerca de 2 min de subida e as reservas de 5 min por bloco. Pela regra de corte, o último bloco, a B0, precisa de 30 min antes do prazo e começa por volta dos 92 min.

**Recomendação: `--duracao-min 150`.** Ela deixa 14,6 min de margem acima da reserva, quase o triplo do mínimo de 5 min pedido. Uma recuperação pode chegar a 29,6 min sem tocar a reserva: 2,7 vezes as esperas projetadas e cerca de 33 vezes a medida. Também mantém a sobra de cerca de 25 min dos blocos para o corte.

**Decisão (parecer pré-operacional, 22/12/2026): `--duracao-min 150`.**

| Item | Valor |
| --- | --- |
| Guarda | 165 min |
| Pior caso estimado | 182 min |
| Reserva obrigatória | 45 min |
| Margem adicional | 14,6 min |

São estimativas, não garantias. A mudança é só no argumento do comando: nenhum código mudou.

**Proteção operacional** (já prevista; não muda código): se a recuperação passar de 15 min depois do fim dos passos, o operador avisa o coordenador e segue o plano (§6, item 3) dentro da reserva. Nenhuma recuperação paralela é iniciada.

## 10. Pendências e verificação pré-operacional

A lista objetiva, com a situação de cada item, está em [`verificacao_pre_operacional.md`](verificacao_pre_operacional.md).

**Decididos no parecer pré-operacional de 22/12/2026:**
- duração de 150 min;
- 18 casos sem visão;
- hipóteses HJ1 a HJ4 mantidas (com o orçamento de memória do Whisper);
- latência só descritiva;
- pacote dos avaliadores (`datasets/pacote_avaliadores/`) e hashes congelados (`datasets/MANIFESTO_F1.sha256`).

**Pendências que dependem do coordenador:**
- avaliadores R1, R2 e R3 e a etapa 1 da F1;
- confirmação de Leandro Alexandre Freitas como responsável pela exclusividade;
- aviso aos usuários;
- painel;
- preenchimento da lista;
- autorização expressa.

**Decisões do auditor depois de `aa45e90`, já incorporadas:**
- desvio da E2, §14.3: §4;
- correção da §8: plano e §3;
- regra humano × automático: `revisao_f1.md`, §3.
