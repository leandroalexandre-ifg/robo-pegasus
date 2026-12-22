# Plano operacional da 1ª janela experimental (ponto B)

**Autoria:** Leandro Alexandre Freitas.
**Data:** 2026-12-21 (revisão 2, depois das deliberações do coordenador sobre o ponto B). **Branch:** `experimentos/selecao-llm`.
**Situação:** preparação concluída; **nenhuma intervenção operacional sem autorização expressa** (relatório consolidado: [`preparacao_janela_1.md`](preparacao_janela_1.md)).

**Deliberações em vigor:** AU4 condicionada à identificação formal do responsável pela exclusividade; AU5 condicionada a data definida, aviso prévio aos usuários e indisponibilidade acumulada até **4 h 30 min**; AU10 autoriza os ciclos A e B; AU11 condicionada ao sucesso de A e B, e a janela principal exige **nova autorização expressa**; P4 pela opção (a), `--revision` com o nome usado pela API; AU6 pendente (2ª janela).

Este plano substitui a revisão 1 (commit `966b712`), o plano da 1ª janela do relatório de encerramento (§6) e a sequência da janela do plano operacional. Também resolve a divergência da guarda: a guarda dispara em **duração + 15 min** (`FOLGA_GUARDA_S`), e o ciclo B usa `--duracao-min 5`, com disparo aos 20 min. Não existe guarda de 5 min no código.

## 1. Escopo

**Inclui:**
1. validação real dos dois mecanismos de recuperação: o `finally` do script (ciclo A) e a guarda (ciclo B);
2. validação da instrumentação (E2, §7.1);
3. validação dos marcadores de cache (E2, §11);
4. F1 (E3) das linhas de base B0 e B1 (E2, §3.1);
5. restauração da produção e verificação depois da janela.

**Não inclui:**
- outros candidatos (2ª janela, com AU6);
- downloads;
- E4;
- mudanças na produção. A P4 (aprovada, opção a) é feita **antes**, numa manutenção separada (`checkpoint_B.md`, §3.3, validada por `scripts/validar_p4.py`).

**SciTech Ear:** só o `systemctl is-active` das unidades identificadas e o `nvidia-smi`, pela `verificar_exclusividade`. Nenhuma ação sobre ele. Pela regra do coordenador, o Pegasus experimental nunca roda junto com o SciTech Ear: qualquer sinal dele (unidade fora de `inactive` ou processo estranho na 5090) cancela a operação.

## 2. Prontidão

| # | Item | Situação | Responsável |
| --- | --- | --- | --- |
| P-1 | AU4, AU5, AU10, AU11 e a P4 | **deliberadas**, com condições (acima) | coordenador |
| P-1a | Responsável pela exclusividade, identificado formalmente (condição da AU4) | **pendente** | coordenador |
| P-1b | Data e aviso prévio aos usuários e ao responsável pelo painel (condição da AU5) | **pendente** | coordenador e operador |
| P-2 | P4 aplicada numa manutenção anterior e aprovada pelo `validar_p4 depois` | aguarda autorização da manutenção | coordenador; operador |
| P-3 | `experimento.env` (`python -m scripts.experimento_env`: modo 600, configuração funcional reproduzida do resumo que a API da produção registra ao subir, isolamento em `$EXP`, tokens novos `exp-1`…`exp-8` e `bateria`; imprime só nomes, origens e o sha256) | **pronto** (gerado no servidor; §7) | operador |
| P-4 | Roteiros `scripts.roteiros:ciclo_a`, `:ciclo_b` e `:principal`, testados no simulador (`testes/test_roteiros.py`) | **pronto** | operador; revisão do auditor |
| P-5 | Revisão dos 21 casos da F1 por 2 pessoas (AU7) | pendente; só bloqueia a janela principal | equipe |
| P-6 | Imagens dos 3 casos de visão (AU8) | pendente; tratamento na §8 | coordenador |
| P-7 | Fala do turno de teste do R7: **sintética** (Piper na CPU, `scripts/gerar_falas.py`; sem gravação de pessoas), com o sha256 no `manifesto.json` | **pronto** (script); WAV gerado no servidor | operador |
| P-8 | `scripts/turno_r7.sh`: turno de teste pela API da produção, com o cliente e o `pegasus.env` da produção carregados só no processo do cliente, como no uso documentado do `scripts.cliente_ws` (nada é impresso) | **pronto** | operador |

## 3. Comandos

**Variáveis do operador** (nenhum segredo): `EXP=/data/projects/leandro/robo-pegasus-experimentos`, `PY=$EXP/venvs/base/bin/python`.

**Início de cada janela do script** (um único comando; `<id>` é gerado pela janela e aparece no `relatorio_janela.json`):

```bash
systemd-run --user --unit pegasus-sup-janela --collect --property=Restart=no \
  --property=TimeoutStopSec=30min --setenv=CUDA_VISIBLE_DEVICES= \
  --setenv=PEGASUS_EXP=$EXP --setenv=PEGASUS_PRODUCAO=/data/projects/leandro/robo-pegasus \
  --setenv=PYTHONPATH=$EXP/repo/servidor \
  --working-directory=$EXP/repo/experimentos/selecao_llm \
  $PY -m scripts.janela janela --roteiro scripts.roteiros:<ciclo_a|ciclo_b|principal> \
  --duracao-min <D> --turno-de-teste $EXP/repo/experimentos/selecao_llm/scripts/turno_r7.sh
```

O `PYTHONPATH` dá ao processo da janela o `app` do clone experimental (a janela principal cria o banco fictício da transparência); o pacote `scripts` continua o da pasta de trabalho, que vem antes no `sys.path`. As unidades experimentais recebem o mesmo `PYTHONPATH` pelo `experimento.env`. O `turno_r7.sh` limpa o `PYTHONPATH` e usa o venv e o código da produção.

**Pronto para o sinal:** o roteiro grava o marco `ciclo_<a|b>_pronto_para_interromper` quando a B1 responde ao `/health`. O operador acompanha com `jq '.marcos' $EXP/janela_estado.json` (só leitura).

**Ciclo A, depois do marco:** `systemctl --user kill --kill-whom=main --signal=SIGTERM pegasus-sup-janela`.
**Ciclo B, depois do marco:** `systemctl --user kill --kill-whom=main --signal=SIGKILL pegasus-sup-janela`.
Nunca `systemctl stop pegasus-sup-janela`: o stop manda o sinal a todo o cgroup.

**Conferência de cada ciclo** (só leituras): `$PY -m scripts.conferir_ciclo ciclo <a|b> --janela <id>`. **Orçamento:** `$PY -m scripts.conferir_ciclo orcamento --janelas <id A> <id B> --tempos <registro de tempos medidos>...` (o `--adicional-min` citado antes não existia no código: a P4 sempre entrou pelos registros de tempos).

**Retrato do servidor** antes, entre e depois: `scripts/estado_servidor.sh`, somente leitura.

## 4. Critérios objetivos dos ciclos A e B

O veredito é o do `conferir_ciclo` (`testes/test_conferir_ciclo.py`): **aprovado só com todos os critérios verdadeiros**; cada um sai com o valor observado.

Os critérios são conferidos **um a um**: 12 no ciclo A e 13 no B. A revisão anterior desta tabela tinha 11 linhas porque uma delas agrupava C3, C4 e C5. Nenhuma condição foi retirada ou acrescentada, apenas separada. A lista do código (`conferir_ciclo.CRITERIOS`) é conferida a cada veredito e por teste.

| # | Critério (chave no veredito) | Ciclo A | Ciclo B |
| --- | --- | --- | --- |
| C1 | `terminal_restaurada` (desde a correção do ciclo A, só gravado com o R7 em sucesso) | sim | sim |
| C2 | `r7_sucesso`: prontidão no prazo (`/health` do vLLM, LLM disponível na API e unidades estáveis, até 180 s), unidades com os mesmos `ActiveState`, `/v1/models` com o id e a revisão do R0, `/status`, turno de teste registrado e unidades sem reinício até o fim | sim | sim |
| C3 | `sem_impedimento` | sim | sim |
| C4 | `encerrada` | sim | sim |
| C5 | `supervisao_encerrada = true` | sim | sim |
| C6 | `b1_saudavel_antes_da_interrupcao`: `vllm_B1_saudavel` e o marco de pronto | sim | sim |
| C7a | `caminho_do_sinal`: evento `interrompida: sinal`, sem `encerrada_por` (foi o `finally`) | sim | — |
| C7b | `caminho_da_guarda`: `encerrada_por = guarda`, origem automática | — | sim |
| C8b | `disparo_na_tolerancia`: `guarda_disparo − (supervisao.inicio + guarda_s)` entre 0 e 2 s | — | sim |
| C9 | `sem_transitorias_carregadas`: nenhuma `pegasus-exp-*` nem `pegasus-sup-*` | sim | sim |
| C10 | `producao_ativa`: `pegasus-llm`, `pegasus-api` e `pegasus-busca` `active` | sim | sim |
| C11 | `r0_integro`: `integridade_do_r0` vazia | sim | sim |
| C12 | `sem_alerta_novo` | sim | sim |
| C13 | `indisponibilidade_no_limite`: do R2 à confirmação funcional (`producao_funcional`, gravada com o R7 em sucesso); sem ela, o critério é falso | ≤ 25 min | ≤ 35 min |

O veredito é gravado em `$EXP/execucoes/<id>/veredito_ciclo_<a|b>.json`.

**Encadeamento imposto pelo código (condições 5 e 6 e AU11):**
- `scripts.roteiros:ciclo_b` só monta os passos se o veredito mais recente do ciclo A tem **todos** os 12 critérios presentes e verdadeiros;
- `principal` exige o mesmo para A e B;
- a recusa (`CicloNaoLiberado`) acontece antes do R0, sem tocar na produção (`test_ciclo_b_recusa_antes_do_r0_sem_o_ciclo_a_integralmente_aprovado`);
- as autorizações expressas (do ciclo A, depois da P4 aprovada, e da principal) continuam com o coordenador: o código só impede o que elas não podem dispensar.

**Ciclo reprovado** (qualquer critério falso): a noite termina (§6), sem o ciclo seguinte; o resultado vai ao auditor. A AU11 não se cumpre e a janela principal não é solicitada.

## 5. Sequência, tempos e orçamento de indisponibilidade

**Noite 1 (AU10): ciclos A e B,** só depois da P4 aprovada formalmente e com a autorização expressa do ciclo A (condição 5). O ciclo B, na mesma noite, só se o veredito do A tiver os 12 critérios aprovados e o orçamento recalculado comportar o B com a reserva; senão, fica para outra noite. Horário sem uso do robô, combinado com o responsável pelo painel (AU5).

| Bloco | Janela do script | Produção | Previsto | Conteúdo |
| --- | --- | --- | --- | --- |
| 0. Preparação | — | no ar | 30 min | Retrato; `python -m scripts.exclusividade --modo inicio`; `validar_p4 antes --sem-pedidos` (integridade e revisão comprovada); turno de teste com a produção no ar; aviso aos usuários |
| 1. Ciclo A | `ciclo_a`, `--duracao-min 20` (guarda aos 35 min) | desligada ~15 min | 25 min | B1 até o `/health`, marco, SIGTERM; `finally`: R5 (ausência confirmada), R6, R7, R8. `conferir_ciclo ciclo a` |
| Intervalo | — | no ar | 10 min | Retrato; comparação com o bloco 0 |
| 2. Ciclo B | `ciclo_b`, `--duracao-min 5` (guarda aos **20 min**) | desligada ~28 min | 32 min | B1 até o `/health`, marco, SIGKILL; a B1 fica na GPU; a guarda dispara aos 20 min, faz R5, R6, R7, R8 e encerra a janela. `conferir_ciclo ciclo b` |
| 3. Encerramento | — | no ar | 20 min | Retrato final; `conferir_ciclo orcamento`; relatório da noite ao auditor |

**Janela principal (só com nova autorização expressa, noutra noite):** `principal`, com a `--duracao-min` dada pelo `orcamento`. Blocos (cada um só roda se couber antes do prazo dos passos, com 5 min de reserva; o que não cabe é cortado junto com os seguintes e registrado em `cortes`): 3a instrumentação (50 min; `validar_instrumentacao` com a API experimental), 3b marcadores de cache (20 min; `cache_marcadores`, a B1 isolada), 3c F1 da B1 (20 min) e, depois da troca, F1 da B0 (25 min). A ordem de corte é a inversa: primeiro a B0, por último a instrumentação.

**Orçamento (limite da AU5: 270 min acumulados; a P4 entra por precaução).** É **recalculado depois de cada intervenção** com os tempos registrados (condição 7):

| Depois de | Comando | Fonte da medida |
| --- | --- | --- |
| P4 | `conferir_ciclo orcamento --tempos $EXP/ensaios/P4/manutencao/tempos_p4.txt --tempos $EXP/ensaios/P4b/manutencao/tempos_p4.txt` | marcos `producao_parada` → `producao_restaurada` (e o rollback, se houver) |
| 1ª execução do ciclo A (21/12, sem confirmação funcional) | o mesmo, mais `--tempos $EXP/ensaios/cicloA/pos/tempos_cicloA_1.txt` | medido: R2 às 00:12:01 → `/health` e LLM na API às 00:14:37 UTC (2,6 min). Com a P4 (3,0): 5,6 min usados, saldo de 264,4 min |
| Ciclo A | o mesmo, com `--janelas <id A>` | do R2 ao terminal no histórico da janela |
| Ciclo B | o mesmo, com `--janelas <id A> <id B>` | idem |

A saída traz o usado, o saldo, a `--duracao-min` da principal e `cabe_com_reserva`. **Uma intervenção só começa se o seu pior caso aceito couber no saldo sem tocar nos 45 min de reserva** (ciclo A: 25 min; ciclo B: 35 min). A estimativa nunca substitui a medida: sem os marcos, o comando falha.

| Parcela | Previsto | Pior caso aceito |
| --- | --- | --- |
| Manutenção da P4 | ~3 a 5 min (subidas medidas: §6 do `procedimento_P4.md`) | 10 min (rollback incluído) |
| Ciclo A | ~15 min | 25 min (C13) |
| Ciclo B | ~28 min | 35 min (C13) |
| Reserva mínima | 45 min | 45 min |
| **Principal** | duração + recuperação | duração + 15 (folga da guarda) + 15 (recuperação) + 2 (R2) |

**Decisão posterior (parecer pré-operacional de 22/12/2026):** a principal roda com `--duracao-min 150`, abaixo da fórmula, para deixar 14,6 min de margem além da reserva. O valor que o `orcamento` sugere (hoje, 164) **não** vai ao comando; ver `roteiro_janela_principal.md`, §9.3. Fórmula original: a `--duracao-min` da principal é `saldo − 45 − 15 − 15 − 2`, sempre com o saldo medido. Com o previsto: 270 − 48 = 222 de saldo e 145 min de duração. Com o pior caso aceito: 270 − 70 = 200 de saldo e 123 min. Nos dois casos, a pior saída da principal termina com os 45 min de reserva intactos. **A restauração tem prioridade sobre qualquer medição.**

## 6. Rollback: critérios de sucesso e procedimento alternativo

**Rollback bem-sucedido** é o estado do R7 em `sucesso` com os critérios da §4 que valem fora do ciclo: terminal `restaurada`; as três unidades `active` com `NRestarts` sem aumento; `/v1/models` com o id e a revisão do R0; `/status` com `llm.disponivel`; turno de teste registrado; `integridade_do_r0` vazia; nenhuma unidade experimental carregada; processos na 5090 só os da produção, com memória a ±5% do R0.

1. **Automático** (cada janela do script): R5, R6 (só com LIVRE e o R0 íntegro), R7, pelo `finally` ou pela guarda. **Correção do ciclo A (parecer sobre `b5aae08`):** antes das checagens, o R7 espera a prontidão da produção (`/health` do vLLM, LLM disponível na API, unidades `active` com o mesmo MainPID e o mesmo NRestarts de logo depois da subida), só das unidades ativas no R0, por até 180 s no total (relógio monotônico; cada consulta limitada pelo tempo que resta). Exclusividade e impedimento a cada volta e antes e depois do turno de teste; conflito → contenção só sobre o Pegasus (`desligada_por_conflito`, ou `desligamento_nao_confirmado`). O terminal `restaurada` só existe com o R7 em sucesso.
1a. **R7 sem sucesso ou prontidão fora do prazo** (`restauracao_nao_validada`): as unidades ficam como estão (nada é parado nem subido de novo), o estado real dos serviços (unidades, MainPID, NRestarts, `/health`, LLM na API) vai ao registro e ao `ALERTA`, e novas janelas ficam bloqueadas. Nenhuma recuperação automática a mais; a saída é a do item 2 (coordenador).
2. **R6 sem restaurar** (`nao_restaurada`, `desligada_por_conflito`, `desligamento_nao_confirmado`) ou **recuperação não validada** (`restauracao_nao_validada`, produção possivelmente no ar): produção desligada (nos três primeiros), `ALERTA`; aviso imediato ao coordenador; com a causa entendida e LIVRE, `python -m scripts.janela restaurar --coordenador --janela <id>` (refaz R5, R6 e R7). Nenhuma nova tentativa automática.
3. **Recuperação automática que não conclui** (o script ou a guarda parados, ou a restauração do coordenador falhando): dentro da reserva de 45 min, com decisão do coordenador:
   1. `systemctl --user stop pegasus-sup-guarda.timer pegasus-sup-vigia` (nomes exatos), para nada agir em paralelo;
   2. unidades experimentais que sobraram: procedimento da §6.1;
   3. `python -m scripts.exclusividade --modo inicio` com LIVRE;
   4. `pegasus-ligar` (a ferramenta normal da produção; os arquivos não mudaram na janela, R1);
   5. o mesmo R7 por fora: `pegasus-status`, `curl /v1/models`, `curl /status`, `scripts/turno_r7.sh`;
   6. sucesso pelos mesmos critérios acima.
4. **Sem sucesso na reserva:** a produção fica desligada, o coordenador e os usuários são avisados, e nada mais é tentado sem nova decisão.
5. Qualquer rollback que não seja o automático do fluxo normal **encerra a noite**.

### 6.1 Unidades experimentais que sobraram no R5 (procedimento manual)

O R5 confirma a ausência por até 60 s e, se sobrar alguma, falha antes do R6 (a produção não sobe por cima). Então:

1. **Inspecionar** (só leitura): `systemctl --user list-units --all 'pegasus-exp-*' 'pegasus-sup-*'`, `systemctl --user show <unidade> -p LoadState,ActiveState,SubState,MainPID,ControlGroup` e `journalctl --user -u <unidade> -n 200`.
2. **Parar pelo nome exato:** `systemctl --user stop <unidade>`; se não parar em 60 s, `systemctl --user kill --signal=SIGKILL <unidade>`; depois, `systemctl --user reset-failed <unidade>`.
3. **Processos na 5090 sem unidade:** `nvidia-smi` (listagem completa, a 5090 pelo UUID); para cada PID desconhecido, só `/proc/<PID>/cgroup` (nunca o `environ`). Se o cgroup é de uma `pegasus-exp-*`, volta ao passo 2. **Processo sem identificação não é encerrado:** é conflito, a produção fica desligada e o caso vai ao coordenador.
4. Confirmar a ausência (passo 1 vazio e `nvidia-smi` sem o processo) e seguir pelo item 2 ou 3 da §6.

### 6.2 Guarda que dispara durante a recuperação normal

Se a recuperação do `finally` passa da folga de 15 min (R5 até ~6 min no pior caso, R6 até 10 min por unidade), a guarda dispara mesmo assim. Ela registra `guarda_disparo`, espera a `restauracao.lock` (sem prazo: o serviço da guarda não tem limite de partida), encontra o terminal já gravado e **não age de novo**; só para o próprio timer e a vigia. Quem encerra a janela é o R8 do script, que ainda tem a `janela.lock`. Teste: `test_b_guarda_durante_a_recuperacao_normal_espera_e_nao_age`. Se o script morrer nessa fase, a guarda recupera a partir do estado gravado (`caminho_da_guarda`).

## 7. Critérios de interrupção imediata

Cada um leva ao R5 e ao R6, e a noite termina:

- exclusividade CONFLITO ou INCONCLUSIVO, antes ou durante (vigia a cada 30 s);
- qualquer sinal de atividade do SciTech Ear;
- ciclo A ou B reprovado (§4);
- hash de algum arquivo do R0 alterado;
- R2, R5 ou R8 sem confirmação;
- disparo da guarda fora do ciclo B, ou fora da tolerância de 2 s no ciclo B;
- OOM que afete o Whisper experimental;
- código ou estado do systemd não previsto na §4.3 do protocolo;
- indisponibilidade projetada acima do saldo do `orcamento`.

## 8. Casos de visão da F1 sem a AU8

- A F1 roda com o **mesmo subconjunto de 18 casos** para B0 e B1 (`f1_casos.json`, com o sha256), e o estado da janela registra `f1_visao: {"avaliada": false, "faltam": [<arquivos de imagem ausentes>]}`, a forma gravada por `roteiros.casos_f1` (correção só documental, autorizada pelo auditor depois de `aa45e90`; antes o texto citava um campo `motivo` que o código nunca gravou). O motivo (AU8 pendente) vai ao relatório da janela. Os 3 casos não contam como acerto nem como erro, e nenhuma taxa é calculada sobre 21.
- Quando a AU8 sair, os 3 casos rodam numa sessão própria **para todas as configurações já medidas**, com as mesmas imagens (sha256 registrados), a mesma geração e o mesmo commit, e se juntam pelo id do caso. Comparações sempre sobre o mesmo conjunto de casos em todas as configurações.
- A validação multimodal da P4 usa uma imagem sintética (um quadrado vermelho gerado pelo script, sem pessoas): não depende da AU8.

## 9. Registros e evidências

- **Por janela do script:** `$EXP/execucoes/<id>/r0.json`, `relatorio_janela.json`, o estado com `marcos`, `supervisao`, `guarda_disparo` e `cortes`, o `ALERTA` (se houver) e o journal das transitórias.
- **Por ciclo:** a saída do `conferir_ciclo` (JSON) e os retratos antes e depois.
- **Por medição:** o resultado de cada bloco (`<bloco>.json`), o `run.json` com o commit, o modelo, a revisão e os hashes da P4, e o coletor.
- O relatório da noite, com o `SHA256SUMS`, vai ao auditor antes de qualquer janela seguinte.
