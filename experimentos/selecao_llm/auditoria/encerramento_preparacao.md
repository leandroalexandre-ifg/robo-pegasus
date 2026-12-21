# Encerramento da preparação experimental (revisão final P1 a P3)

Autoria: Leandro Alexandre Freitas. Data: 2026-12-21. Branch `experimentos/selecao-llm`.

**Referência do parecer:** `84c711c`.

**Escopo:** só as pendências P1, P2 e P3, a revalidação pontual da E2, a proposta para a P4 e o plano da 1ª janela.

## 1. Resultado

| Item | Situação |
| --- | --- |
| P1: precisão do timer da guarda | **corrigido** (`911194d`); disparo real aos 60,141 s (atraso de 0,141 s) |
| P2: confirmação do encerramento das transitórias | **corrigido** (`911194d`, `b1fed74`); o R8 confirma nos dois caminhos, na prática e nos testes |
| P3: retrato do servidor | **corrigido** (`220a156`); sem contar a si mesmo, com processos pelos cgroups e falhas como `ERRO` |
| Ensaio da E2 adaptado | `8768fc3` |
| Suíte experimental (só CPU) | **227 passaram** (eram 209); ruff sem apontamentos; GPU igual antes e depois dos testes |
| Revalidação pontual da E2 | disparo natural, cancelamento e os dois caminhos do R8: **todos aprovados**, código 0 |
| Produção | intacta durante toda a etapa |
| P4: revisão do modelo | continua não comprovada; proposta na §5 |
| E3 e E4 | não iniciados |

**Diff corretivo:** [`evidencias_ensaios/revisao_final_P1_P3.diff`](evidencias_ensaios/revisao_final_P1_P3.diff), só código e testes de `84c711c` a `8768fc3`. São 4 arquivos, com 375 linhas acrescentadas e 51 removidas; o sha256 começa por `bb12e920a1af258e`.

**Evidências:** [`evidencias_ensaios/E2R/`](evidencias_ensaios/E2R/), com os hashes em `SHA256SUMS_E2R`. Os resultados dos testes estão em `E2R/pytest.txt` e `E2R/ruff.txt`.

## 2. Correções

**P1: timer.**
- A guarda usa `opcoes_timer()`: `--on-active=<s>s --timer-property=AccuracySec=1s`.
- O ensaio da E2 usa as mesmas opções, e o `systemctl show` confirmou `AccuracyUSec=1s`.
- A tolerância experimental do disparo é de **2 s**. Ela mede a precisão da guarda neste servidor e **não é garantia de tempo real**: a carga do sistema, a suspensão do gerenciador de usuário ou um relógio ajustado podem atrasar o disparo.
- Teste: `test_p1_guarda_com_precisao_de_1s`.

**P2: encerramento das transitórias.** Duas funções novas em `janela.py`:

1. `estado_transitoria` classifica uma unidade, pelo nome exato, por `systemctl show -p LoadState,ActiveState`:

   | Classificação | Quando |
   | --- | --- |
   | `descarregada` | `not-found` e `inactive` |
   | `parada` | carregada, `inactive` ou `failed` |
   | `ativa` | `active` |
   | `em_transicao` | `activating`, `deactivating`, `reloading` ou `refreshing` |
   | `desconhecido` | erro, timeout, campos ausentes ou combinação inesperada |

2. `parar_transitorias` faz, para cada unidade e pelo nome exato:
   - lê os PIDs do cgroup, validado por `cgroup_da_unidade`, antes do `stop`;
   - dá o `stop`. O código 0 exige a unidade `parada` ou `descarregada`. O código 5 só é aceito com a unidade `descarregada`. Qualquer outro código, timeout, `desconhecido`, estado inconsistente (ativa depois do `stop`, ou carregada com código 5) ou transição além do prazo bloqueia;
   - por fim, nenhum PID que estava nos cgroups pode seguir vivo nem na 5090. A consulta da GPU com falha também bloqueia.

Onde as funções são usadas:
- **R8** (`encerrar_supervisao`): timer, serviço da guarda (no fluxo principal) e vigia, um a um.
- **R5** (`limpar_inferencia`): cada `pegasus-exp-*` listada, pelo nome exato. Antes, a parada era por `stop 'pegasus-exp-*'` e a confirmação só pela listagem; agora também com a ausência dos PIDs.
- As unidades da produção (`parar_confirmado`, `estados_individuais`) e a verificação de exclusividade **não mudaram**. As duas funções novas recusam nomes fora dos prefixos `pegasus-exp-` e `pegasus-sup-` (teste próprio).

**Testes de regressão:**
- os códigos reais da E2: `stop` 5 depois do disparo e serviço da guarda coletado com o timer;
- o bloqueio em cada caso: código 5 com a unidade carregada, código 1, unidade que resiste, `show` com falha ou timeout, `stop` com timeout, cgroup ilegível, processo órfão, GPU sem resposta;
- transição além do prazo;
- a classificação dos estados;
- a recusa de unidades da produção;
- o R5 pelo nome exato e com processo remanescente.

Expectativas alteradas, cada uma justificada no próprio teste: o R5 e o R8 deixam de parar por padrão de nome e passam a parar unidade por unidade.

**P3: retrato do servidor** (`scripts/estado_servidor.sh`).
- Processos experimentais pelos cgroups das unidades `pegasus-exp-*`/`pegasus-sup-*` carregadas.
- Os processos do venv experimental **fora** dessas unidades entram numa contagem à parte, excluindo a cadeia de processos do próprio retrato.
- Falha do `systemctl` ou do `pgrep` aparece como `ERRO na consulta`, nunca como 0.

Verificado no servidor (`E2R/p3/`):

| Caso | Resultado |
| --- | --- |
| a) comando de inspeção com os nomes procurados no próprio texto | 0 (antes, 1) |
| b) `python -c "time.sleep(40)"` do venv experimental lançado fora das unidades | detectado: 1, com o PID |
| c) `systemctl` e `pgrep` falsos com falha | `ERRO` nas duas contagens |
| d) retrato tirado durante a revalidação da E2 (`E2R/durante.txt`) | o PID da vigia de teste pelo cgroup da unidade (1) e o processo do ensaio fora das unidades (1), separados |

## 3. Revalidação pontual da E2

Feita com as mesmas condicionantes da E2: pré-verificações, só unidades `pegasus-sup-teste-*`, comandos inofensivos, limpeza pelos nomes exatos e retratos. A execução foi a `E2R/execucao`, id `1d24ac`, no commit `8768fc3`.

| Cenário | Resultado |
| --- | --- |
| Pré-verificações | sem supervisão anterior, sem estado de janela real, exclusividade **LIVRE** (SciTech `inactive`/`inactive`) |
| Propriedades | `Restart=no`, `CollectMode=inactive-or-failed`, diretório, interpretador absoluto, variáveis, import e cgroup iguais aos da E2; `AccuracyUSec=1s` |
| a) Disparo natural | **60,141 s** depois da criação: **atraso de 0,141 s** (tolerância de 2 s). Antes da P1: 87,5 s |
| c1) R8 como a guarda (`guarda_servico=False`), depois do disparo | **ok**: o timer já descarregado (código 5 aceito pela conferência) e a vigia parada e coletada; sem alerta |
| b) Cancelamento antecipado | guarda cancelada aos 10,07 s; **nenhum disparo** em 80 s |
| c2) R8 do fluxo principal (`guarda_servico=True`) | **ok**: timer, serviço e vigia confirmados; sem alerta |
| Limpeza | todas as unidades `not-found`, `list-units` vazio e nenhum processo de marcador |

Nenhum alerta foi gerado: o diretório `exp/` do ensaio nem chegou a ser criado.

## 4. Produção

O retrato `E2R/antes.txt` é igual ao do início da E2. O `E2R/depois.txt` é **idêntico** ao `antes.txt`, fora a data. Os valores, constantes desde a E0:

- os três serviços em `active/running`, com MainPIDs 2828499, 2934072 e 2816844, `NRestarts=0` e o mesmo instante de ativação;
- na 5090, só 2828858 (15.196 MiB) e 2934072 (2.402 MiB);
- checkout em `05558ce` com 0 alterações, freeze `0c9707c2b17ebefa`;
- hashes das configurações sem mudança e API com HTTP 200;
- 0 unidades transitórias, 0 processos nelas e 0 processos do venv experimental fora delas.

No SciTech Ear, só `is-active` e `nvidia-smi`, pela verificação de exclusividade.

## 5. P4: proposta de comprovação da revisão

> **Substituída no checkpoint B** ([`checkpoint_B.md`](checkpoint_B.md), §3): trocar o `PEGASUS_MODELO` pelo caminho do snapshot quebraria a API, que usa a mesma variável como nome do modelo. O procedimento válido usa `--revision <commit>`.

A limitação continua registrada. A produção não foi reiniciada e `--aceitar-revisao-nao-comprovada` não foi usado.

**Proposta**, para uma reinicialização programada e autorizada da produção, fora deste branch e por decisão do coordenador:

1. **Antes de parar:**
   - registrar `refs/main` e a lista de `snapshots/` do cache;
   - registrar o sha256 do `config.json`, do `model.safetensors.index.json` e de cada `*.safetensors` do snapshot `b7b02b9b…`, que são ligações para `blobs/`. Nos arquivos de pesos (LFS), o nome do blob é o próprio sha256 e confere com o hash publicado no Hub.
2. **Fixar a revisão pelo caminho:**
   - no perfil `servidor/llm/qwen3.5-9b.env`, trocar o modelo pelo caminho do snapshot (`…/snapshots/b7b02b9b0e128b5961be3226ce85d71cd52a94a7`);
   - acrescentar `--served-model-name RedHatAI/Qwen3.5-9B-FP8-dynamic`, para que a API, o painel orçamentário e os clientes continuem pedindo o mesmo nome;
   - commit na `main`, com o procedimento normal de implantação.
3. **Depois de subir:**
   - a linha `non-default args` do log passa a mostrar o caminho com o commit, que é a prova que o R0 e o R7 da janela já sabem ler;
   - conferir `/v1/models`, o nome servido e um turno de teste.
4. **Rollback:** reverter o commit do perfil e reiniciar. O cache não muda.

**Nas subidas experimentais:**
- sempre o caminho do snapshot com o commit;
- registrar no `run.json` o sha256 de `config.json`, do índice e de cada arquivo de pesos, mais o repositório, o commit e o tamanho.

**Até a decisão:** a janela aborta antes do R2 (desligar a produção), como projetado. A outra opção é o coordenador aceitar formalmente a limitação para essa janela, com registro no relatório.

## 6. Plano da 1ª janela experimental

> **Substituído no checkpoint B** por [`plano_janela_1.md`](plano_janela_1.md) (guarda de duração + 15 min, ciclo B com `--duracao-min 5`, tempos e rollback consolidados).

**Objetivo:**
1. validar a recuperação real da produção;
2. validar a instrumentação e os marcadores de cache;
3. fazer a F1 das linhas de base.

As outras configurações da F1 ficam para a 2ª janela.

**Duração:** cerca de 4 h com a produção desligada, numa janela noturna (J1), mais 30 min de preparação com a produção no ar. Pela regra do coordenador, a 5090 fica inteira para o Pegasus, porque o SciTech Ear não roda ao mesmo tempo.

| Bloco | Duração | Conteúdo |
| --- | --- | --- |
| 0. Preparação (produção no ar) | 30 min | retrato; `verificar_exclusividade`; conferência dos artefatos baixados (hashes); `pre_janela`; aviso aos usuários e ao responsável pelo painel orçamentário, que usa o mesmo vLLM |
| **1. Ensaio da recuperação real (primeiro, antes de qualquer benchmark)** | 60 min | R0, R1 e R2 reais; subida da B1 experimental. **Ciclo A:** interromper o script da janela de propósito (o `trap` executa R5, R6 com verificação, R7 e R8) e conferir a produção de volta, igual ao R0. **Ciclo B:** nova janela com a guarda de 5 min, deixando-a disparar, e a mesma conferência. Se algum ciclo não restaurar como previsto, **a janela termina** e o problema vai ao relatório |
| 2. Validação da instrumentação | 60 min | API experimental com a B1 (E2, §7.1) |
| 3. Marcadores de cache | 30 min | E2, §11, com a B1 |
| 4. F1 de B0 e B1 | 60 min | E2, §3.1: carga com a revisão fixa, memória com o pico do Whisper, 21 pedidos e determinismo |
| 5. Encerramento | 20 min | R5, R6 (com verificação), R7, R8; relatório |

**Recursos:**
- cerca de 4 h de GPU e 4,5 h de produção indisponível;
- sem downloads para esta janela: B0 e B1 são o 9B FP8 já em `modelos/`, lido pelo snapshot `b7b02b9b`;
- esforço humano: cerca de 5 h de acompanhamento e 3 h de relatório.

**Modelos candidatos:**
- 1ª janela: B0 e B1.
- 2ª janela: F1 do 9B NVFP4, do 27B AWQ (já em `modelos/`), do Qwen3.6 35B-A3B e do S5-nano FP8, com a B1 no início e no fim, em quadrado latino. Os três modelos novos somam cerca de 39–41 GB, baixados **antes**, para `$EXP/modelos/`, pelo commit e com hashes.
- Exploratórios fora desta campanha: Qwen4 35B-A3B e Nemotron.

**Dependências (do plano operacional, §5):**

| # | Dependência |
| --- | --- |
| AU4 | responsável pela exclusividade |
| AU5 | data da janela e aviso aos usuários e ao painel |
| AU10 | uso real das unidades transitórias |
| AU11 | autorização do B |
| AU6 | downloads e licenças, só para a 2ª janela |
| P4 | decisão (§5) |
| Pendências humanas | revisão e imagens dos casos da F1 e selo da bateria V |

**Critérios de interrupção imediata:**
- verificação de exclusividade CONFLITO ou INCONCLUSIVO, antes ou durante (vigia a cada 30 s);
- falha de qualquer ciclo do ensaio da recuperação;
- hash de algum arquivo do R0 alterado;
- R2 ou R5 sem desligamento confirmado (`desligamento_nao_confirmado`);
- R8 sem confirmação;
- OOM que afete o Whisper experimental;
- disparo da guarda fora do ciclo B;
- qualquer indício de atividade do SciTech Ear;
- comportamento inesperado do systemd.

**Rollback:**
- automático pelo R5, R6 (só com LIVRE), R7 e R8, pelo `trap` ou pela guarda;
- se o R6 não restaurar: a produção fica desligada, com o alerta em `$EXP/ALERTA` e no journal, e só o coordenador recupera (`restaurar --coordenador`);
- os arquivos da produção nunca são alterados na janela, então a restauração é subir as mesmas unidades do R0. O R1 confere os hashes.

## 7. Matriz de rastreabilidade (parecer da finalização)

| Exigência | Onde | Evidência | Situação |
| --- | --- | --- | --- |
| P1: `AccuracySec=1s` explícito | `janela.opcoes_timer`, `iniciar_supervisao` | `test_p1_guarda_com_precisao_de_1s`; `AccuracyUSec=1s` no show | atendida |
| P1: teste de regressão | idem | idem | atendida |
| P1: disparo natural de 60 s com o atraso registrado | `ensaio_e2` | `E2R/execucao/resultado.json`: atraso de 0,141 s | atendida |
| P1: tolerância de 2 s, sem promessa de tempo real | `TOLERANCIA_DISPARO_S`; §2 | este relatório | atendida |
| P2: R8 e caminhos equivalentes (R5) | `parar_transitorias`, `encerrar_supervisao`, `limpar_inferencia` | `test_p2_*` | atendida |
| P2: descarregada × ativa × em transição × desconhecido | `estado_transitoria` | `test_p2_estado_das_transitorias` | atendida |
| P2: código 5 só com a unidade descarregada | `parar_transitorias` | `test_p2_r8_da_guarda_depois_do_disparo_aceita_o_codigo_5`, `test_p2_codigo_5_com_a_unidade_parada_mas_carregada_e_inconsistente` | atendida |
| P2: nomes exatos, um a um | idem | `test_r8_com_nomes_de_teste_…`, `test_p2_r5_para_cada_unidade_…` | atendida |
| P2: ausência de processos remanescentes | idem (PIDs dos cgroups, vivos e na 5090) | `test_p2_r5_com_processo_…`, caso `orfaos` | atendida |
| P2: erros, timeouts e estados desconhecidos ou inconsistentes bloqueiam | idem | `test_p2_r8_continua_bloqueando` (9 casos), `test_p2_em_transicao_…` | atendida |
| P2: sem flexibilizar a produção nem a exclusividade | `parar_confirmado`, `estados_individuais`, `exclusividade.py` sem mudança | `test_p2_unidades_da_producao_…`; diff | atendida |
| P3: sem contar o próprio comando | `estado_servidor.sh` | `E2R/p3/a_sem_processos.txt` | atendida |
| P3: processos pelos cgroups e PIDs | idem | `E2R/durante.txt` | atendida |
| P3: processos de teste fora das transitórias, à parte | idem | `E2R/p3/b_com_processo_fora.txt` | atendida |
| P3: falha de consulta não é ausência | idem | `E2R/p3/c_consultas_falhando.txt` | atendida |
| P3: comparação antes e depois | idem | `E2R/antes.txt` = `E2R/depois.txt` | atendida |
| Validação: suíte só na CPU e ruff | servidor | `E2R/pytest.txt` (227), `E2R/ruff.txt`, `E2R/gpu_antes_testes.txt` | atendida |
| Validação: cenários a, b e c da E2 | `ensaio_e2` | `E2R/execucao/` | atendida |
| P4: limitação mantida, sem reinício, sem `--aceitar-…` | — | §4 e §5 | atendida |
| P4: proposta de comprovação e snapshot pelo commit nas subidas experimentais | — | §5 | atendida |
| Restrições absolutas | — | §4 | atendidas |
| Plano da 1ª janela, com a recuperação real primeiro | — | §6 | atendida |
| Autoria | documentos e commits | `Autoria:` nos documentos; `--author` nos commits | atendida |

## 8. Pendências que continuam

1. **Autorizações administrativas:** AU4, AU5, AU10, AU11 e, para a 2ª janela, AU6.
2. **Decisão sobre a P4.**
3. **Pendências humanas:** revisão e imagens dos casos da F1 e selo da bateria V.
4. **Documental:** a tabela do E2, §4.3, ainda descreve o R5 e o R8 com `stop` por padrão de nome e o `pegasus-status` no R7. O código segue os pareceres: paradas pelo nome exato desde esta revisão e R7 sem o `pegasus-status` desde o 5º parecer. A correção do texto fica para a revisão documental que o auditor indicar.

A preparação experimental fica encerrada. Aguardo só as autorizações administrativas e o parecer final do auditor.
