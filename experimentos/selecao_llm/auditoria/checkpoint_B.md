# Transição para o ponto de controle B

**Autoria:** Leandro Alexandre Freitas.
**Data:** 2026-12-21. **Branch:** `experimentos/selecao-llm`.
**Escopo:** só as atividades do parecer de transição para o checkpoint B:
1. finalização documental e técnica;
2. procedimento da P4, preparado e **não executado**;
3. plano da 1ª janela;
4. solicitação única de autorizações.

Os ensaios E0, E1 e E2 não foram repetidos.

## 1. Resultado

| Item | Situação | Onde |
| --- | --- | --- |
| §4.3 do protocolo conforme o código | **feito**: reescrita (revisão 5) | `relatorios/E2_protocolo.md`, §4.3 e §21 |
| Divergência da guarda: 5 min no plano × 15 min de folga no código | **resolvida**: vale o código (duração + 15 min, com a justificativa); o ciclo B usa `--duracao-min 5`, com disparo aos 20 min | §4.3; `plano_janela_1.md` |
| `ControlGroup` ausente ou vazio | **corrigido** (`3ae901c`): vazio numa unidade ativa era aceito como "sem PIDs" | §2.1 |
| Ausência das unidades experimentais no fim do R5 | **implementada** (`3ae901c`) | §2.2 |
| Achado: a guarda não encerrava a janela | **corrigido** (`9b8f29b`) | §2.3 |
| Testes de regressão | **247 passaram** (eram 227; 20 novos, todos `test_b_*`), só na CPU; ruff limpo; GPU igual antes e depois | `evidencias_ensaios/B/` |
| P4: procedimento e hashes | **preparado**: 27 arquivos conferidos contra os blobs, sem divergência. **Corrigi a proposta anterior, que quebraria a API** | §3; `evidencias_ensaios/P4/` |
| Plano da 1ª janela | **consolidado** num documento | [`plano_janela_1.md`](plano_janela_1.md) |
| Autorizações | **solicitação única** | §4 |
| Produção | **intacta**: os mesmos MainPIDs (2828499, 2934072, 2816844), `NRestarts=0`, os mesmos processos na 5090 | `B/gpu_antes.txt`, `B/gpu_depois.txt` |

**Diff corretivo:** [`evidencias_ensaios/revisao_checkpoint_B.diff`](evidencias_ensaios/revisao_checkpoint_B.diff), só código e testes de `4b9b48d` a `9b8f29b`. São 2 arquivos, com 250 linhas acrescentadas e 15 removidas; o sha256 começa por `32771f28f9c70339`.

**Hashes das evidências:** `evidencias_ensaios/SHA256SUMS_B`.

## 2. Finalização técnica

### 2.1 `ControlGroup` ausente ou vazio

**Antes:**
- `_pids_transitoria` tratava `ControlGroup` vazio como "nenhum PID" em qualquer estado;
- numa unidade ativa (estado inconsistente), o R5 e o R8 paravam a unidade sem a lista de PIDs, e a conferência dos processos remanescentes ficava vazia;
- `pids_das_unidades`, usada na produção, já recusava esse caso.

**Agora:** a mesma consulta lê `ControlGroup`, `LoadState` e `ActiveState`.

| Situação | Tratamento |
| --- | --- |
| campo `ControlGroup` ausente na saída | indeterminado: falha antes de qualquer stop |
| vazio, com a unidade descarregada (`not-found` e `inactive`) ou parada (`inactive` ou `failed`) | sem PIDs: vale |
| vazio, com a unidade ativa, em transição ou num estado desconhecido | indeterminado: falha antes de qualquer stop |
| preenchido, mas não é o cgroup da própria unidade no gerenciador do usuário | indeterminado (já era) |
| erro, timeout ou cgroup ilegível | indeterminado (já era) |

**Testes:**
- `test_b_cgroup_vazio_ou_ausente_com_a_unidade_ativa_bloqueia_o_r5`: o R5 falha, nenhum stop é dado, e a recuperação termina em `nao_restaurada`, sem subir a produção;
- `test_b_cgroup_vazio_em_transicao_ou_desconhecido_bloqueia`;
- `test_b_cgroup_vazio_com_a_unidade_parada_ou_descarregada_vale`;
- `test_b_cgroup_ausente_numa_unidade_parada_tambem_bloqueia`.

### 2.2 Ausência das unidades experimentais no fim do R5

Depois da parada confirmada de cada unidade, `ausencia_confirmada` exige que **nenhuma** unidade `pegasus-exp-*` continue listada:
- as transitórias têm `--collect` e somem depois do stop;
- o prazo é de 60 s;
- uma unidade remanescente, mesmo parada, ou uma listagem com erro, falha o R5;
- sem R5, o R6 não sobe a produção.

**Ajuste do simulador:** ele passou a descarregar só as unidades criadas com `--collect`, como o systemd. Sem esse ajuste, 26 testes antigos falhavam, porque o simulador mantinha as unidades paradas na listagem. Nenhuma expectativa de teste antigo mudou.

**Testes:**
- `test_b_r5_confirma_a_ausencia_das_unidades_experimentais`;
- `test_b_r5_com_unidade_ainda_carregada_bloqueia_o_r6`;
- `test_b_r5_com_a_listagem_final_falhando_bloqueia_o_r6`.

### 2.3 Achado ao conferir a §4.3: a guarda não encerrava a janela

**O problema:**
- no caminho da guarda (script da janela morto), a guarda recuperava a produção e parava a supervisão, mas nunca marcava a janela como encerrada;
- a janela seguinte ficaria bloqueada por "não foi encerrada", sem caminho autorizado de saída;
- isso inclui a janela principal logo depois do ciclo B do plano.

**A correção** (`caminho_da_guarda`, `9b8f29b`):
- a guarda registra o encerramento (`encerrada_por: guarda`) e o `relatorio_janela.json` **só** se conseguir a trava da janela, ou seja, com o script morto;
- com o script vivo, quem encerra é o `finally` dele;
- terminais recusados continuam bloqueando a próxima janela.

**Testes:**
- `test_b_guarda_com_o_script_morto_encerra_e_libera_a_proxima_janela`;
- `test_b_guarda_com_o_script_vivo_nao_encerra_por_ele`;
- `test_b_guarda_que_nao_restaura_encerra_mas_a_recusa_bloqueia`;
- `test_b_guarda_atrasada_de_outra_janela_nao_encerra_nada`.

### 2.4 Outros ajustes da §4.3 ao código

**Diferenças do texto antigo**, todas corrigidas no protocolo:
- o R5 e o R8 não usam mais o padrão de nome (`stop 'pegasus-exp-*'`, `stop 'pegasus-sup-*'`);
- o R2 é feito por `systemctl stop` com a parada confirmada, sem o `pegasus-desligar`;
- o R7 não usa o `pegasus-status`;
- o R0 registra os hashes que o código de fato confere (todos os perfis `servidor/llm/*.env` e o `vllm_serve.py`);
- o `scripts/pre_janela.sh` citado na §4.2 não existe: a verificação antes da janela é `python -m scripts.exclusividade --modo inicio`.

**Acrescentado:**
- **O comando de início da `pegasus-sup-janela`.** O código não cria essa unidade.
- **A regra de interrupção.** Use `systemctl kill --kill-whom=main`, nunca `systemctl stop`: o stop sinaliza todo o cgroup, inclusive os comandos da própria recuperação, e mata o script ao fim do `TimeoutStopSec`.

### 2.5 Limite desta validação

As regras novas (§2.1 a §2.3) foram validadas **só no simulador**: os ensaios não foram repetidos, por ordem do parecer. O comportamento do systemd em que elas se apoiam foi observado na E2:
- descarga das transitórias com `--collect`;
- código 5 de unidade descarregada;
- `LoadState=not-found`.

A primeira validação real é o ciclo A e o ciclo B da 1ª janela.

## 3. P4: fixação da revisão do Qwen3.5 9B FP8

### 3.1 Correção da proposta anterior

A proposta do relatório de encerramento (§5) era trocar o `PEGASUS_MODELO` do perfil pelo caminho do snapshot e acrescentar `--served-model-name`. **Isso quebraria a API:** o perfil `llm.env` também é lido pelo `pegasus-api`, que usa o `PEGASUS_MODELO` como nome do modelo nas requisições (`app/config.py`, `llm_modelo`). A API passaria a pedir o caminho do snapshot, e o vLLM, servindo o nome do repositório, recusaria.

**Procedimento corrigido:**
- `PEGASUS_MODELO` continua igual;
- a revisão vai em `--revision <commit>`, dentro de `PEGASUS_LLM_ARGS`. Essa variável só o vLLM usa.

Confirmado no código do vLLM 0.33 instalado (`vllm/config/model.py`), por leitura somente:
- com `--revision`, o modelo continua aberto pelo nome do repositório, e o nome servido não muda;
- o tokenizer segue a revisão do modelo (`tokenizer_revision = revision`);
- com o commit de 40 dígitos, o `huggingface_hub` usa direto `snapshots/<commit>` do cache, sem consultar `refs/main`.

**Prova, para o R0 e o R7:** a linha `non-default args` passa a ter `'revision': 'b7b02b9b…'`. A linha `Initializing a V1 LLM engine` passa a ter `revision=b7b02b9b…, tokenizer_revision=b7b02b9b…`. Hoje mostra `revision=main`. `revisao_do_modelo` aceita essa forma de prova (`3ae901c`):
- só com um commit de 40 dígitos;
- `tokenizer_revision` diferente, nome de ramo ou commit abreviado não comprovam.

Testes: `test_b_p4_revisao_comprovada_pelo_argumento_revision` e `test_b_p4_revisao_sem_prova`.

### 3.2 Hashes do snapshot `b7b02b9b0e128b5961be3226ce85d71cd52a94a7`

Calculados em 2026-12-21, com prioridade mínima de CPU e de disco, só por leitura do cache da produção. A lista completa dos dois snapshots e a conferência estão em `evidencias_ensaios/P4/`.

| Arquivo | Tipo | Tamanho (bytes) | sha256 |
| --- | --- | --- | --- |
| `model.safetensors` | pesos | 13.520.203.008 | `98f26147df49984e6808c6635e03b5b4a6fd8df9fe378e775175342b551a0621` |
| `model_mtp.safetensors` | pesos (MTP) | 486.582.848 | `e9f83dae0fed4d0633fba652cd7eb942642491a283b11072c3cfc77731e0fae9` |
| `model.safetensors.index.json` | índice | 69.794 | `39f85ed764720e2eeb2773019c9076b7f072e8e1dfe62bb50a6b9cb1357b0042` |
| `config.json` | configuração | 16.402 | `d0e02c2d648f75aa6bd7affb2e9db415ce2ca0c64b2ae8c2526f4df33c334e19` |
| `generation_config.json` | configuração | 115 | `265579a8b4ae793b451baf40b93fbb5e8c19a197899ad36c787f838ca8303254` |
| `recipe.yaml` | configuração (quantização) | 275 | `97dd3783433cc72dadedcd485c28c1626ce44f33dc77c1a83132877f9c289859` |
| `preprocessor_config.json` | processador (visão) | 390 | `27225450ac9c6529872ee1924fcb0962ff5634834f817040f444118116f4e516` |
| `video_preprocessor_config.json` | processador (vídeo) | 385 | `7768af27c1fafa9cc9011c1dc20067e03f8915e03b63504550e11d5066986d13` |
| `tokenizer.json` | tokenizer | 12.807.982 | `5f9e4d4901a92b997e463c1f46055088b6cca5ca61a6522d1b9f64c4bb81cb42` |
| `tokenizer_config.json` | tokenizer | 16.710 | `316230d6a809701f4db5ea8f8fc862bc3a6f3229c937c174e674ff3ca0a64ac8` |
| `vocab.json` | tokenizer | 6.722.759 | `ce99b4cb2983d118806ce0a8b777a35b093e2000a503ebde25853284c9dfa003` |
| `merges.txt` | tokenizer | 3.353.259 | `a9d356d7bdf1ef4949e3e748e95b8e10ad9d4e2e838eddc38a0a7b6b94d1db8d` |
| `chat_template.jinja` | template | 7.756 | `a4aee8afcf2e0711942cf848899be66016f8d14a889ff9ede07bca099c28f715` |
| `README.md` | documentação | 9.049 | `147e60f0018ca1279b7c3f5c768acc0a55ed87c2ef9ca0741b3c285df8536736` |

**Integridade:** os 27 arquivos dos dois snapshots conferem com o nome do blob, sem divergência:
- nos arquivos LFS, o nome do blob é o sha256 publicado no Hub;
- nos outros, o nome é o hash de objeto do git (`sha1("blob <tamanho>\0" + conteúdo)`).

**O que muda entre os dois snapshots do cache:**
- **iguais:** os pesos, o índice, `config.json`, `generation_config.json`, `recipe.yaml` e `chat_template.jinja`;
- **diferentes:** `tokenizer.json` e `tokenizer_config.json`;
- **só no `b7b02b9b`:** `vocab.json`, `merges.txt`, `preprocessor_config.json` e `video_preprocessor_config.json`;
- **só no `790f0576`:** `processor_config.json`.

A incerteza sobre a revisão carregada, portanto, é sobre o **tokenizer e o processador**, nunca sobre os pesos.

**Evidência indireta,** não comprovante, de que a produção carregou o `b7b02b9b`:
- o `refs/main` aponta para ele desde 2026-12-07;
- o vLLM subiu em 2026-12-16;
- o cache não tem nenhum snapshot posterior.

O comentário do perfil ainda diz "revisão 790f057" e fica desatualizado até a P4.

### 3.3 Procedimento, para executar só com a autorização expressa do coordenador

> **Substituído** como procedimento a executar por [`procedimento_P4.md`](procedimento_P4.md) (2026-12-21). Esta seção fica como histórico.

É uma mudança na produção: numa **manutenção separada**, pelo menos um dia antes da 1ª janela. Assim, qualquer efeito aparece no uso normal, sem se misturar aos ensaios. Indisponibilidade prevista: cerca de 5 min.

1. **Antes:**
   - combinar o horário com o responsável pelo painel orçamentário, que usa o mesmo vLLM;
   - confirmar 0 tablets no `/status`;
   - `sha256sum -c` da tabela da §3.2 sobre `snapshots/b7b02b9b…`;
   - retrato (`estado_servidor.sh`);
   - guardar o `non-default args` atual;
   - `python -m scripts.validar_p4 antes --saida $EXP/ensaios/P4/manutencao` (integridade pelo manifesto versionado, perfil, linha do engine, `/v1/models`, `/status`, memória, pedidos de texto, ferramenta e imagem sintética a temperatura 0, e turno de teste pelo `turno_r7.sh`).
2. **Mudança no repositório,** num branch curto a partir da `main` (só o perfil `servidor/llm/qwen3.5-9b.env`):
   - acrescentar `--revision b7b02b9b0e128b5961be3226ce85d71cd52a94a7` ao `PEGASUS_LLM_ARGS`;
   - corrigir o comentário da revisão;
   - **nada mais**: `PEGASUS_MODELO`, unidades, API e painel ficam iguais.
   - O merge na `main` é a mudança de produção e precisa da mesma autorização.
3. **Implantação:**
   - `git pull` na produção;
   - `systemctl --user stop pegasus-api pegasus-llm`;
   - `nvidia-smi`, para confirmar que os processos saíram e que há memória para a mesma fração de 0,45;
   - `pegasus-ligar`. É a mesma sequência do `pegasus-modelo`.
4. **Verificação** (automatizada por `python -m scripts.validar_p4 depois --saida $EXP/ensaios/P4/manutencao`, que compara com a linha de base `validar_p4 antes` tirada no passo 1, ainda com a produção no ar; critérios em `testes/test_medicoes_janela.py`; os itens a seguir são os que ele confere, mais o pedido do painel, feito pelo responsável dele):
   - a linha `non-default args` com `'revision': 'b7b02b9b…'`, e a linha do engine com `revision=` e `tokenizer_revision=` iguais ao commit;
   - `/v1/models` com o id `RedHatAI/Qwen3.5-9B-FP8-dynamic`;
   - `/status` com `llm.disponivel`;
   - turno de teste (`scripts.cliente_ws`, tablet `bateria`);
   - um pedido do painel orçamentário;
   - memória na 5090 a ±5% de antes;
   - `revisao_do_modelo` sobre um R0 só de leitura (`registrar_estado`), com `comprovada: true` e `fonte: args_revision`.
5. **Rollback:**
   - se qualquer verificação falhar, reverter o commit do perfil e repetir o passo 3, em cerca de 5 min;
   - o cache não muda em nenhum dos dois sentidos.
6. **Nas subidas experimentais:**
   - B0, B1 e os candidatos sobem com `--revision <commit>`, ou pelo caminho do snapshot quando o servidor experimental exigir;
   - o `run.json` registra o repositório, o commit e os hashes da tabela.

**Sem a P4:** a janela aborta antes do R2, como projetado, salvo o coordenador aceitar formalmente a limitação nela (`--aceitar-revisao-nao-comprovada`, com registro no relatório). Nesse caso, B0 representaria a produção com a ressalva do tokenizer da §3.2.

## 4. Solicitação única de autorizações ao coordenador

Peço, numa única decisão, as autorizações abaixo para o ponto B. Cada uma pode ser concedida, negada ou condicionada separadamente.

| # | O que se pede | Alcance | Proposta |
| --- | --- | --- | --- |
| **AU4** | Responsável administrativo pela exclusividade entre o Pegasus experimental e o SciTech Ear, e a decisão sobre um mecanismo externo | toda a campanha | indicar o responsável. Sem um mecanismo externo, vale só a proteção unilateral do Pegasus (§4.2), que **cancela** a operação ao menor sinal do SciTech e nunca age sobre ele |
| **AU5** | Janela de indisponibilidade da produção e aviso aos usuários do Pegasus e ao responsável pelo painel orçamentário | 1ª janela | uma noite, com até **4 h 30 min** de produção desligada, dentro de cerca de 6 h de relógio (`plano_janela_1.md`, §4); data a definir pelo coordenador, com pelo menos 2 dias de aviso |
| **AU10** | Execução real das unidades transitórias `pegasus-exp-*` e `pegasus-sup-*` e da guarda | 1ª janela | conforme a §4.3 (revisão 5), inclusive o SIGTERM e o SIGKILL do ensaio da recuperação e a criação do `experimento.env` |
| **AU11** | Início do ponto B | 1ª janela | restrito aos blocos do `plano_janela_1.md`: ciclos A e B, instrumentação, cache e **F1 (E3) só de B0 e B1**. E4 e os outros candidatos continuam bloqueados |
| **P4** | Decisão sobre a revisão do modelo | produção, antes da janela | escolher uma: **(a)** autorizar o procedimento da §3.3 numa manutenção de cerca de 5 min, antes da janela (**recomendado**); **(b)** aceitar formalmente a limitação só para a 1ª janela; **(c)** adiar a janela até decidir |

**Não está nesta solicitação:**
- **AU6** (downloads e licenças), que fica para a 2ª janela;
- **itens que afetam a 1ª janela, mas não são autorização administrativa** (`plano_janela_1.md`, §2):
  - a revisão dos casos da F1 por 2 pessoas (AU7);
  - as imagens de visão (AU8). Sem elas, os 3 casos de visão não rodam.

## 5. Cumprimento das restrições

- **SciTech Ear:** nenhuma intervenção e nenhum comando sobre as unidades dele nesta etapa. O único comando real que o alcança é o `nvidia-smi`, para o retrato da GPU. O `systemctl is-active` real foi usado só nas unidades da produção do Pegasus.
- **E3 e E4:** não iniciados.
- **Downloads:** nenhum. Os hashes foram calculados sobre o cache existente, só por leitura.
- **Produção:**
  - nenhuma mudança e nenhum merge na `main`;
  - o perfil do modelo não foi alterado;
  - a produção não foi reiniciada.
- **Funcionalidades:** nenhuma nova. As mudanças de código são correções de verificação (§2.1 e §2.3), a confirmação exigida pelo parecer (§2.2) e o reconhecimento da prova da P4.

## 6. Commits

- `3ae901c`: `ControlGroup`, ausência no fim do R5 e prova por `--revision`;
- `9b8f29b`: encerramento pela guarda;
- o commit deste relatório, informado na mensagem de entrega.
