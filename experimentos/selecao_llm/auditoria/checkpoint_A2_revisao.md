# Ponto de controle A2: revisão corretiva (4º parecer)

- **Data:** 2026-12-20.
- **Branch:** `experimentos/selecao-llm`, sem merge na `main`.
- **Base:** relatório A2 em `c8e7dae`, com aprovação condicionada no 4º parecer.
- **Commits desta revisão:** `761e8ee`, `4467c93`, `cf606c4` e o commit deste relatório.
- **Estado:** correções implementadas e testadas só na CPU, com serviços simulados. **O Checkpoint B continua bloqueado.** Aguardando o novo parecer do auditor e a autorização expressa do coordenador.

## 1. Restrições cumpridas

| Restrição | Como |
| --- | --- |
| Não iniciar o B | nenhuma janela, nenhuma unidade `pegasus-exp-*` ou `pegasus-sup-*` criada (`systemctl --user list-units` com 0 linhas) |
| Sem GPU para inferência ou treino | testes com `CUDA_VISIBLE_DEVICES=` vazio; processos na 5090 iguais antes e depois |
| Sem modelos novos e sem benchmarks | nenhum download; nenhum modelo carregado |
| Produção intacta | checkout em `05558ce`, limpo; freeze do `.venv` com o mesmo sha256; os três serviços ativos o tempo todo |
| Só o clone experimental e o venv isolado | `$EXP/repo` e `$EXP/venvs/base` |
| Bateria V | não foi escrita, consultada nem acessada |
| SciTech Ear | **nenhuma ação** (seção 8) |

## 2. Matriz de rastreabilidade

Classificação: **C** corrigido; **PC** parcialmente corrigido; **NC** não corrigido; **NA** não aplicável.

### 2.1 Máquina de estados da janela (§2 do parecer)

Arquivo: `experimentos/selecao_llm/scripts/janela.py` (reescrito). Testes: `testes/test_janela.py` (reescrito, 43 testes).

| # | Apontamento | Causa | Correção | Funções | Testes | Classe |
| --- | --- | --- | --- | --- | --- | --- |
| 2.1 | Persistir todos os terminais | só `restaurada` era gravada (em `fase`); `nao_restaurada` e `desligada_por_conflito` ficavam só na memória do processo | estado em `$EXP/janela_estado.json` com `fase`, `terminal`, `motivo`, `origem` e histórico; terminais `restaurada`, `nao_restaurada`, `desligada_por_conflito`, `mantida_desligada`, `cancelada_antes` e `abortada_antes` | `atualizar`, `_terminal`, `recuperar` | `test_r6_sem_livre_nao_sobe_e_persiste`, `test_timeout_na_subida_e_terminal_persistido` | C |
| 2.2 | Sem nova tentativa depois de uma recusa | como a recusa não era persistida, a guarda ou o `finally` podiam repetir o R6 | caminho automático com terminal gravado devolve o estado sem agir | `recuperar` | `test_recusa_nao_e_revertida_por_caminho_automatico`, `test_concorrentes_nao_revertem_a_recusa` | C |
| 2.3 | Automática × autorizada pelo coordenador | não havia distinção | `origem` = `automatico` ou `coordenador` (`restaurar --coordenador --janela ID`); só o coordenador sai de `nao_restaurada` e `desligada_por_conflito`, e nunca repete uma restauração concluída | `recuperar`, `main` | `test_recuperacao_do_coordenador_sai_da_recusa`, `test_coordenador_nao_reexecuta_uma_restauracao_concluida` | C |
| 2.4 | Trava exclusiva durante toda a janela | só havia trava no R6 | `janela.lock` (flock não bloqueante) durante toda a `executar_janela`; janela anterior sem `encerrada` impede outra | `executar_janela`, `_flock` | `test_duas_janelas_nunca_rodam_juntas`, `test_janela_anterior_sem_encerramento_impede_outra` | C |
| 2.5 | Escrita atômica e identificação inequívoca | `write_text` direto; o arquivo `fase` não tinha id | arquivo temporário + `fsync` + `os.replace`; id `AAAAMMDD-HHMMSS-<6 hex>`; toda leitura-modificação-escrita confere o id sob `estado.lock`; guarda e vigia recebem `--janela ID` | `escrever_atomico`, `atualizar`, `novo_id` | `test_escrita_atomica_nao_deixa_temporarios`, `test_estado_de_outra_janela_e_recusado` | C |
| 2.6 | Guarda e vigia confirmadas antes de desligar a produção | o `systemd-run` era chamado sem conferir o resultado | código de retorno de cada `systemd-run` e `is-active` de `pegasus-sup-guarda.timer` e `pegasus-sup-vigia` antes do R2; se falhar, a supervisão para e o estado é `abortada_antes`, sem tocar na produção | `iniciar_supervisao` | `test_falha_ao_iniciar_a_supervisao_aborta_antes_de_desligar` (2 casos), `test_supervisao_que_nao_fica_ativa_aborta_antes_de_desligar` | C (comportamento real do `systemd-run` só no ensaio; seção 6) |
| 2.7 | Nada experimental inicia ou reinicia depois do cancelamento | a inicialização não consultava o cancelamento, e a unidade podia ter reinício automático | `iniciar_inferencia` confere, sob `operacoes.lock`, a fase `experimento`, a ausência de cancelamento e o id; `cancelar` usa a mesma trava; unidades com `Restart=no`; o roteiro recebe um `Contexto` e para no cancelamento | `iniciar_inferencia`, `cancelar`, `Contexto` | `test_nada_inicia_depois_do_cancelamento`, `test_cancelamento_concorrente_com_a_inicializacao`, `test_inferencia_so_inicia_na_fase_de_experimento` | C |
| 2.8 | Encerramento efetivo antes do R6 | o R5 só esperava os PIDs saírem da GPU, sem olhar as unidades | o R5 confirma que nenhuma `pegasus-exp-*` está fora de `inactive`/`failed` e que a consulta da GPU funciona; o R6 verifica no modo `restauracao`, em que processo experimental remanescente é CONFLITO | `limpar_inferencia`, `restaurar` | `test_inferencia_que_nao_encerra_impede_o_r6`, `test_experimental_remanescente_impede_a_restauracao` (exclusividade) | C |
| 2.9 | Falhas e timeouts no R5, R6 e R7 | timeouts e códigos de erro eram ignorados | `Ambiente.rodar` converte timeout e erro em código −1; cada passo trata o código e grava o terminal; o R7 grava `sucesso`, `falha` ou `inconclusivo` | `rodar`, `limpar_inferencia`, `restaurar`, `verificacao_funcional` | `test_falha_ou_timeout_no_r5` (3 casos), `test_timeout_na_subida_e_terminal_persistido`, `test_r7_status_indisponivel_e_inconclusivo` | C |
| 2.10 | Códigos de retorno de iniciar e parar | não eram conferidos | `systemctl start` e `stop`, `systemd-run`, `is-active` e `list-units` conferidos; falha na subida para as unidades já iniciadas | `restaurar`, `_parar`, `desligar_producao`, `iniciar_inferencia` | `test_falha_ao_subir_uma_unidade_para_as_iniciadas`, `test_inicio_da_inferencia_com_codigo_de_erro_levanta`, `test_falha_no_r2_vai_para_a_recuperacao` | C |
| 2.D | Testes concorrentes: guarda, vigia e `finally` | não havia testes concorrentes | 3 threads chamando `recuperar` ao mesmo tempo (barreira), com o sistema simulado protegido por trava | `recuperar`, `passo_vigia` | `test_concorrentes_restauram_uma_vez_so` (1 `start` de cada unidade e 1 entrada de recuperação no histórico), `test_concorrentes_nao_revertem_a_recusa` (0 `start`), `test_vigia_concorrente_com_o_fim_da_janela` | C |

### 2.2 Verificação de exclusividade (§3 do parecer)

Arquivo: `scripts/exclusividade.py` (reescrito). Testes: `testes/test_exclusividade.py` (reescrito, 50 testes).

| Apontamento | Causa | Correção | Testes | Classe |
| --- | --- | --- | --- | --- |
| Códigos de retorno, saídas inválidas, incompletas ou ambíguas | o código era descartado; linhas estranhas eram puladas | `is-active` só com código 0 ou 3, coerente com a saída; `nvidia-smi` só com 0; listagem com exatamente 4 campos e UUID válido; a 5090 exatamente uma vez | `test_codigo_inesperado_do_is_active_e_inconclusivo`, `test_codigo_incoerente_com_a_saida_e_inconclusivo`, `test_listagem_de_gpus_invalida_e_inconclusiva` (6 casos) | C |
| Saída vazia legítima × falha na consulta | saída vazia com erro era lida como "sem processos" | vazia só vale com código 0 e listagem de GPUs válida | `test_saida_vazia_legitima_so_com_codigo_zero`, caso `(6, "")` | C |
| UUID, campos e linhas de processos | linha que não se interpretava era ignorada | toda linha validada (UUID, PID > 0, memória `N MiB`); `process_name` por último, com divisão limitada, porque o nome pode ter vírgula | `test_linha_de_processo_invalida_e_inconclusiva` (6 casos), `test_nome_de_processo_com_virgula_nao_quebra_a_linha` | C |
| Falha nos cgroups, de forma conservadora | erro de leitura era ignorado (`continue`) | qualquer erro (leitura, `systemctl show` sem a propriedade, unidade ativa sem cgroup) dá INCONCLUSIVO | `test_falha_no_cgroup_e_inconclusiva`, `test_falha_ao_obter_as_unidades_autorizadas_e_inconclusiva` (4 casos) | C |
| Supervisão não é consumidora autorizada | os PIDs de `pegasus-sup-*` contavam como do Pegasus | autorizadas só as unidades do modo; supervisão nunca | `test_supervisao_nunca_e_consumidora_autorizada` | C |
| Experimental remanescente na restauração | `pegasus-exp-*` contava como do Pegasus em qualquer momento | modos `inicio` (produção), `experimento` (`pegasus-exp-*`) e `restauracao` (produção) | `test_experimental_remanescente_impede_a_restauracao`, `test_no_experimento_so_a_inferencia_experimental_e_autorizada` | C |
| Nada inconclusivo vira LIVRE | dependia de cada caminho | toda falha levanta `Indeterminado`, que dá INCONCLUSIVO; CONFLITO prevalece | `test_nenhuma_combinacao_inconclusiva_da_livre`, `test_conflito_prevalece_sobre_inconclusivo` | C |
| Limitação unilateral do E2 | — | mantida na docstring do módulo e no E2, §4.2 | — | C |
| Sem consulta real ao SciTech | — | só dublês; um teste confere que o único comando com `scitechear` é o `is-active` | `test_so_consulta_o_scitech_pelo_is_active` | C |

### 2.3 Fidelidade da restauração ao R0 (§4 do parecer)

Arquivo: `scripts/janela.py`; E2, §4.3 (R6) atualizado.

| Apontamento | Causa | Correção | Testes | Classe |
| --- | --- | --- | --- | --- |
| Estado anterior de cada unidade | um `systemctl show` só para as três unidades e um booleano "produção ativa" | `ActiveState`, `SubState`, `MainPID` e `ActiveEnterTimestamp` de cada unidade; lista `ativas` | `test_r0_registra_cada_unidade_e_so_hashes` | C |
| Inspeção do `pegasus-ligar` sem executá-lo | — | lido `servidor/scripts/pegasus-ligar`: sobe sempre a `pegasus-busca`, sobe `pegasus-llm` e `pegasus-api` juntos e decide pela memória livre. Não reproduz um R0 parcial, então o R6 não o usa mais (E2 atualizado) | — | C |
| Restaurar só o que estava ativo | o R6 chamava `pegasus-ligar` | `systemctl --user start` só das unidades ativas no R0, na ordem busca, vLLM e API | `test_restaura_so_as_unidades_que_estavam_ativas`, `test_producao_desligada_no_r0_fica_desligada` | C |
| Estado da API antes da janela | não era registrado | `GET /status` no R0 (se a API estava ativa); R0 incompleto aborta antes do R2 | `test_r0_registra_cada_unidade_e_so_hashes`, `test_r0_incompleto_aborta` | C |
| Hashes de todos os arquivos previstos | o R6 só conferia o `llm.env` | `llm.env` (destino), `pegasus.env`, `pegasus-*.service`, `servidor/llm/*.env` e `servidor/scripts/vllm_serve.py`, conferidos no R6 (antes de subir) e no R7 | `test_arquivo_diferente_do_r0_impede_a_subida` | C |
| Revisão efetivamente carregada do modelo | só o `refs/main` do cache | também o `id` e o `root` de `GET /v1/models` do vLLM da produção e a linha `non-default args`, comparados no R7 | `test_r0_registra_cada_unidade_e_so_hashes` | **PC**: se o vLLM carrega o modelo pelo nome do repositório, o `root` não traz o hash do snapshot, e um `refs/main` trocado entre a subida e o R0 passaria despercebido. A conferência pelo caminho do snapshot no log de carga fica para o ensaio do B |
| Turno funcional obrigatório no R7 | era opcional | com `pegasus-llm` e `pegasus-api` ativas no R0, a janela não começa sem `--turno-de-teste`; sem ele, o R7 dá `inconclusivo` | `test_sem_turno_de_teste_nao_desliga_producao_ativa` | C |
| Resultado do turno e registro de teste | só o código de saída | código 0 **e** uma linha nova no `turnos.jsonl` com `"teste": true` e `tipo` `turno` | `test_r7_turno_que_falha_e_falha`, `test_r7_turno_sem_registro_de_teste_e_falha` | C |
| Sucesso, falha ou inconclusivo explícitos | booleano `ok` | cada checagem é True, False ou None, e o resultado é `sucesso`, `falha` ou `inconclusivo`, persistido em `r7` | `test_r7_status_indisponivel_e_inconclusivo` | C |
| Supervisão preservada até o fim | já era assim | mantido: o R8 só para a guarda e a vigia depois do R6 e do R7 | `test_janela_completa_na_ordem_certa` | C |

### 2.4 Coleta de métricas (§5 do parecer)

Arquivo: `scripts/coletor.py` (reescrito). Testes: `testes/test_coletor.py` (novo, 17 testes; os 5 antigos estão incluídos nele).

| Apontamento | Causa | Correção | Testes | Classe |
| --- | --- | --- | --- | --- |
| Processos a 5 Hz no pico do Whisper | processos só a 1 Hz | `--processos-hz 5` (consulta a cada 200 ms) | `test_processos_a_5hz_com_falhas_registradas` | C |
| Frequência obtida | não era calculada | `integridade().frequencia_hz` pelas amostras válidas (relógio monotônico); `resumo.json` por fonte | `test_integridade_frequencia_obtida_e_lacunas`, `test_resumo_a_partir_dos_brutos` | C |
| Relógio monotônico | `time.time()` | cada amostra tem `t` (parede, para datas) e `m` (monotônico, para intervalos); prazos e energia usam `m` | todos os de coleta | C |
| Falhas, inválidas, lacunas inicial e final, encerramento prematuro | só as lacunas internas | `invalida` e `erro` gravados; lacunas inicial, final e internas; evento `encerramento_prematuro`, que invalida a fonte | `test_integridade_lacunas_inicial_final_e_invalidas`, `test_gpu_detecta_encerramento_prematuro`, `test_integridade_sem_amostras_ou_prematura_e_invalida` | C |
| Métrica indisponível não é zero | já ficava ausente, mas a análise não tinha regra | `serie()` devolve None para erro ou métrica ausente | `test_metrica_indisponivel_e_ausente_nunca_zero`, `test_metrics_http_sem_sucesso_e_erro_nao_zero` | C |
| Timeout no `nvidia-smi` | leitura sem prazo na GPU; processos sem limite | `wait_for` na linha da GPU (com reabertura do processo) e na consulta de processos (com `kill`) | `test_gpu_sem_resposta_grava_timeout`, `test_processos_a_5hz_com_falhas_registradas` | C |
| HTTP sem sucesso no `/metrics` | 500 era lido como texto Prometheus | `status_code != 200` vira `erro: http N`; falha de conexão vira o nome do erro | `test_metrics_http_sem_sucesso_e_erro_nao_zero`, `test_metrics_fora_do_ar` | C |
| Dados brutos | só os valores interpretados | `bruto` em cada amostra da GPU e dos processos; eventos por fonte | `test_gpu_grava_amostras_brutas_invalidas_e_fim` | C |
| Energia: GPU inteira, incremental e estimada por operação | só total e incremental | `gpu_inteira_wh`, `incremental_wh` e `duracao_medida_s`; `energia_por_operacao` rotulada como **estimada** e None se a medida é inválida | `test_energia_trapezoidal_repouso_e_estimativa_por_operacao`, `test_lacuna_acima_de_1s_nao_entra_e_invalida_acima_de_1pct` | C |

### 2.5 Instrumentação (§6 do parecer)

Arquivos: `servidor/app/pipeline/execucao.py`, `llm.py`, `turno.py`. Testes: `servidor/testes/test_execucao.py` (9 funções de teste novas e 2 alteradas).

| Apontamento | Causa | Correção | Testes | Classe |
| --- | --- | --- | --- | --- |
| Desativação efetiva | a `ContextVar` era sempre posta, então as chamadas eram medidas mesmo com a chave desligada (só não iam ao registro) | `turno.falar` põe a `Execucao` só com `PEGASUS_INSTRUMENTACAO=1`; desligada, o contexto é None, nenhuma chamada é medida e o pedido vai sem `stream_options` | `test_desligada_nao_mede_chamadas_nem_deixa_contexto` | C |
| Isolar e restaurar o contexto | `ativar()` fazia `set` sem `reset`: dentro do gerador assíncrono, o valor ficava no contexto da sessão depois do turno | `execucao.no_turno()` (gerenciador de contexto com `reset` do token, também em cancelamento); `falar` virou um invólucro de `_falar` | `test_contexto_restaurado_e_isolado`, `test_turno_interrompido_restaura_o_contexto_e_cancela_a_chamada` | C |
| TTFT no streaming × latência sem streaming | em chamada sem fluxo, o "TTFT" era a latência inteira | `Chamada.fluxo`; sem fluxo, `ttft_ms` = None e a latência fica em `duracao_ms`; `fluxo` vai ao registro | `test_chamada_sem_fluxo_tem_latencia_e_nao_ttft` | C |
| Cancelada sem `usage` é ausente | os tokens já ficavam None; porém chamada não terminada aparecia como "cancelada" | tokens None conferidos; chamada não terminada aparece como `pendente` | `test_cancelada_sem_usage_tem_tokens_ausentes`, `test_chamada_sem_fim_fica_pendente_e_sem_tokens` (expectativa alterada, ver 3.2) | C |
| Respostas híbridas | só `llm` ou `deterministica` | `origem_texto` = `hibrida` quando há frases das duas origens | `test_resposta_hibrida` | C |
| Origem do texto entregue | "llm" bastava haver texto anterior de uma chamada de resposta; texto gerado e descartado podia contaminar a frase seguinte | a frase é `llm` só se ela está no texto devolvido e não descartado das chamadas de resposta (`origem_da_frase(frase)`); `_descartar_texto` marca a chamada como `descartada` | `test_origem_pela_frase_entregue_e_nao_pelo_texto_anterior`, `test_consenso_depois_de_geracao_descartada_e_deterministico` | C |
| Simultâneos, interrupções, prévias e auxiliares | sem testes | dois turnos em paralelo (`gather`), cada um com a sua `Execucao` e os seus tokens; turno interrompido; a prévia tem `Turno` e tarefa próprios (`sessao._acompanhar_previa`), então o mesmo isolamento vale | `test_turnos_simultaneos_tem_cada_um_a_sua_execucao`, `test_turno_interrompido_restaura_o_contexto_e_cancela_a_chamada`, `test_previa_cancelada_*` (de `test_main.py`) | C |

### 2.6 Bateria isolada (§7 do parecer)

Arquivo: `scripts/bateria_isolada.py` (reescrito). Testes: `testes/test_bateria_isolada.py` (29 testes, 18 deles novos).

| Apontamento | Causa | Correção | Testes | Classe |
| --- | --- | --- | --- | --- |
| JSON Schema completo | só os campos obrigatórios eram conferidos | `jsonschema.validate` (biblioteca já no venv isolado, 4.26.0): tipos, obrigatórios, `maxLength`, `maxItems`, itens | `test_json_validado_contra_o_esquema_inteiro` (6 casos) | C |
| Fluxo incompleto | fim sem `[DONE]` passava como resposta | `completa` só com `[DONE]`, `finish_reason` e sem erro; senão `erro = fluxo_incompleto` | `test_fluxo_sem_done_e_incompleto_e_nao_penaliza`, `test_fluxo_com_done_mas_sem_finish_reason_e_incompleto` | C |
| Ids únicos por execução, caso, seed e repetição | não havia | `item = execucao:caso:seed:repeticao:repeticao_do_caso` | `test_identificadores_e_geracao_efetiva` | C |
| Não misturar execuções | a saída era aberta em `append` | saída e manifesto criados com `x` (recusa se existem); `ler_resultados` recusa execuções misturadas e itens repetidos | `test_saida_existente_e_recusada`, `test_leitura_recusa_execucoes_misturadas_e_itens_repetidos` | C |
| Geração efetiva de cada candidato | não era registrada | `geracao` por resposta (o que foi no pedido) e `manifesto.json` (modelo, `root`, geração base, seeds, hash dos casos) | `test_identificadores_e_geracao_efetiva` | C |
| Seeds e determinismo | a seed não era registrada por resposta, e o determinismo era um booleano | `seed` por resposta; `determinismo()` aponta os casos variáveis; `--seeds-determinismo` usa as `seeds_determinismo` da A1 (E2, §14.1). **Achado novo:** o `[agora: …]` usava a hora real, então o prompt mudava a cada execução; agora o instante é fixo (`AGORA_FIXO`, no manifesto) | `test_determinismo_aponta_os_casos_variaveis`, `test_agora_fixo_deixa_o_pedido_igual_em_execucoes_diferentes` | C |
| Modelo, parser, template e infraestrutura | não havia classificação | `origem_falha`: `infraestrutura` (HTTP, timeout, fluxo incompleto), `duble`, `parser_ou_template` (chamada no texto sem extração) e `modelo` (ferramenta errada, ausente ou desnecessária; JSON inválido com fluxo completo) | `test_classificacao_da_ferramenta` (4 casos), `test_chamadas_extraidas_e_chamada_no_texto` | **PC**: separar parser de template exige repetir com outro template, como o E2 (§6) já prevê; fica para a análise humana |
| Falha do dublê não penaliza o modelo | não havia regra | retorno injetado com a marca `DUBLE_SEM_GRAVACAO 599` → `duble`, `pontuavel = False`; infraestrutura também não é pontuada; `resumo_f1` conta à parte | `test_duble_sem_gravacao_nao_penaliza_o_modelo`, `test_fluxo_sem_done_e_incompleto_e_nao_penaliza` | C |

### 2.7 Cegamento e bateria V (§8 do parecer)

Arquivos: `scripts/cego.py`, `scripts/baterias.py`, `datasets/bateria_V_instrucoes.md`. Testes: `testes/test_cego_baterias.py` (5 novos).

| Apontamento | Causa | Correção | Testes | Classe |
| --- | --- | --- | --- | --- |
| Sem metadados da configuração | já eram só três campos, mas sem teste de campos extras nem de repetição | campos extras descartados; resposta repetida (caso, configuração, repetição) é recusada | `test_cegamento_descarta_metadados_extras_e_recusa_repeticao` | C |
| Autorreferências sem alterar a resposta | não havia | `autorreferencias.jsonl` só para o coordenador (item e termos), com a resposta intacta | `test_autorreferencia_e_apontada_sem_alterar_a_resposta` | C |
| Chave protegida desde a criação | `chmod 600` depois de escrever: janela em que a chave ficava legível | `os.open(..., O_CREAT \| O_EXCL, 0o600)`: nasce com 600 e nunca sobrescreve | `test_chave_criada_protegida_e_nunca_sobrescrita` | C |
| Contagens, validade do selo e custódia | o selo não conferia a composição; não havia conferência na entrega | `selar` confere I1 40, I2 30, I3 50, I4 50 e I6 30 (200); `conferir-selo` recalcula hash e contagens na F4; procedimento de custódia em 5 passos | `test_composicao_da_v_conferida`, `test_selo_detecta_arquivo_alterado` | C. **O selo em si continua pendente com o coordenador** |

### 2.8 Testes obrigatórios (§9 do parecer)

| Exigência | Onde | Classe |
| --- | --- | --- |
| Suíte completa do servidor | 1.641 passam (seção 3) | C |
| Suíte completa dos experimentos | 152 passam, estáveis em 10 repetições | C |
| Restauração concorrente | `test_concorrentes_*`, `test_vigia_concorrente_com_o_fim_da_janela` | C |
| Falha na inicialização da supervisão | `test_falha_ao_iniciar_a_supervisao_*`, `test_supervisao_que_nao_fica_ativa_*` | C |
| `nvidia-smi` malformado ou indisponível | `test_listagem_de_gpus_invalida_*`, `test_linha_de_processo_invalida_*`, `test_timeout_*`, `test_gpu_sem_resposta_grava_timeout`, `test_processos_vazio_invalido_e_outra_gpu` | C |
| Cancelamento durante a inicialização experimental | `test_nada_inicia_depois_do_cancelamento`, `test_cancelamento_concorrente_com_a_inicializacao` | C |
| Restauração com estados parciais dos serviços | `test_restaura_so_as_unidades_que_estavam_ativas`, `test_producao_desligada_no_r0_fica_desligada`, `test_falha_ao_subir_uma_unidade_para_as_iniciadas` | C |
| Isolamento da instrumentação | `test_contexto_restaurado_e_isolado`, `test_turnos_simultaneos_*`, `test_desligada_*` | C |
| Integridade das métricas | `test_integridade_*`, `test_resumo_a_partir_dos_brutos` | C |
| `ruff check` e `ruff format --check` | sem apontamentos nas duas pastas (0.17.4, a versão da produção) | C |

## 3. Evidências dos testes

### 3.1 Antes e depois

| Suíte | Antes (`c8e7dae`) | Depois (`cf606c4`) |
| --- | --- | --- |
| `servidor/` | 1.632 passam | **1.641 passam** em 87,98 s |
| `experimentos/selecao_llm/` | 60 passam | **152 passam** em 7,3 s; 10 repetições seguidas, todas com 152 |
| `ruff check` / `ruff format --check` | limpos | limpos (116 e 22 arquivos) |

Comando, no clone experimental, só na CPU:

```bash
env CUDA_VISIBLE_DEVICES= HF_HUB_OFFLINE=1 HF_HOME=$EXP/cache/hf XDG_STATE_HOME=$EXP/estado \
    XDG_CACHE_HOME=$EXP/cache/xdg TMPDIR=$EXP/tmp PEGASUS_EXP=$EXP/tmp/exp-falso \
    PEGASUS_PRODUCAO=$EXP/tmp/producao-falsa $EXP/venvs/base/bin/python -m pytest -q -p no:cacheprovider
```

A pasta falsa `$EXP/tmp/exp-falso` nem chegou a ser criada: os testes só gravam em diretórios temporários do pytest.

### 3.2 Testes alterados e por quê

Nenhum teste foi alterado só para a implementação passar. As mudanças de expectativa:

| Teste | Mudança | Justificativa |
| --- | --- | --- |
| `test_exclusividade.py`, `test_janela.py` | reescritos | a interface mudou (modos, PIDs pelo cgroup, máquina de estados, `Contexto`). Todas as expectativas antigas continuam cobertas: estados que impedem, saídas que não se interpretam, timeout, UUID ausente, processo alheio, ordem da janela, R6 sem LIVRE, conflito depois da subida, vigia |
| `test_chamada_sem_fim_conta_como_cancelada` → `test_chamada_sem_fim_fica_pendente_e_sem_tokens` | "cancelada" → "pendente" | uma chamada ainda em curso quando o turno é registrado não foi cancelada; misturar as duas distorcia a contagem de cancelamentos (§6 do parecer) |
| `_turno()` em `test_execucao.py` | liga `PEGASUS_INSTRUMENTACAO=1` por padrão | com a desativação efetiva, sem a chave nada é medido; estes testes medem a instrumentação. O teste novo `test_desligada_*` cobre o caso desligado |
| `test_resumo_f1`, cegamento | assinaturas novas (`Resposta` com o id da execução; `cegar` devolve as autorreferências) | mudança de interface, sem mudança no critério conferido |
| testes do coletor | movidos para `test_coletor.py`; `total_wh` → `gpu_inteira_wh` | separação pedida no §5 (GPU inteira × incremental × estimada) |

## 4. Arquivos e funções modificados

| Arquivo | Funções |
| --- | --- |
| `servidor/app/pipeline/execucao.py` | `no_turno` (no lugar de `ativar`), `Chamada.fluxo/texto/descartar/texto_entregavel/resumo`, `Execucao.chamada/caracteres_llm/origem_da_frase/resultado` |
| `servidor/app/pipeline/llm.py` | `_medir(fluxo=)`, `_descartar_texto`, `_medido`, `_ler_fluxo`; emoção e extração com `fluxo=False` |
| `servidor/app/pipeline/turno.py` | `falar` (invólucro com `no_turno`), `_falar`, chamada de `origem_da_frase(item)` |
| `experimentos/selecao_llm/scripts/exclusividade.py` | reescrito: `estados_das_unidades`, `_gpu_presente`, `processos_na_5090`, `ler_cgroup`, `unidades_autorizadas`, `propriedades`, `pids_autorizados`, `verificar_exclusividade(modo)` |
| `experimentos/selecao_llm/scripts/janela.py` | reescrito: estado persistido, travas, `registrar_estado`, `r0_incompleto`, `iniciar_inferencia`, `cancelar`, `limpar_inferencia`, `desligar_producao`, `restaurar`, `verificacao_funcional`, `recuperar`, `iniciar_supervisao`, `encerrar_supervisao`, `passo_vigia`, `executar_janela` |
| `experimentos/selecao_llm/scripts/coletor.py` | reescrito: `ler_processos`, `serie`, `integridade`, `energia`, `energia_por_operacao`, `Gravador`, `coletar_gpu`, `coletar_processos`, `coletar_metricas`, `resumo` |
| `experimentos/selecao_llm/scripts/bateria_isolada.py` | `_fala_atual` (instante fixo), `geracao_efetiva`, `executar_caso` (completude), `validar_json`, `classificar`, `rodar` (manifesto, ids, recusa de saída existente), `ler_resultados`, `determinismo`, `resumo_f1` |
| `experimentos/selecao_llm/scripts/cego.py` | `autorreferencias`, `cegar`, `escrever_protegido` |
| `experimentos/selecao_llm/scripts/baterias.py` | `selar` (por bateria), `conferir_composicao`, `conferir_selo`, subcomando `conferir-selo` |
| `experimentos/selecao_llm/relatorios/E2_protocolo.md` | §4.3, R6: sem `pegasus-ligar`, só as unidades ativas no R0, terminais persistidos |
| `experimentos/selecao_llm/datasets/bateria_V_instrucoes.md` | composição conferida e custódia |

## 5. Evidências de isolamento da produção

Medidas em 2026-12-20, depois do último commit de código (`cf606c4`):

| Verificação | Resultado |
| --- | --- |
| Checkout da produção | `05558ce` (main), `git status --porcelain` vazio |
| `git worktree list` da produção | uma entrada só |
| Freeze do `.venv` da produção | sha256 `0c9707c2b17ebefafc7fa3ba2d5d0d91b4533f579c85b17b74c69fafaf1295e9` (igual ao registrado antes do A2) |
| Freeze do venv isolado | o mesmo sha256 |
| Serviços da produção | `pegasus-llm`, `pegasus-api` e `pegasus-busca` ativos |
| Unidades experimentais e de supervisão | nenhuma (`list-units 'pegasus-exp-*' 'pegasus-sup-*'` com 0 linhas) |
| Processos na 5090, antes e depois da suíte | os mesmos (vLLM e API da produção) |
| Ocupação de `$EXP` | 21 GB, sem mudança |
| Downloads nesta revisão | nenhum no servidor. No Mac, o `uvx` baixou o `ruff 0.17.4` só para formatar |

## 6. Limitações remanescentes

1. **Tudo simulado.** Ficam para o ensaio do B: o `systemd-run --user` real (nome do timer da guarda, `--collect`, `Restart=no`, `EnvironmentFile`), o `flock` entre processos de unidades diferentes (os testes usam threads, que no Linux têm a mesma semântica para `flock` com descritores separados), a taxa real do `nvidia-smi -lms 200` e da consulta de processos a 5 Hz (cada consulta é um processo novo, e a frequência obtida é registrada justamente por isso) e os nomes das métricas do vLLM 0.33.
2. **Revisão carregada do modelo (PC):** ver 2.3.
3. **Parser × template (PC):** ver 2.6.
4. **Origem de uma frase mista:** se uma única frase juntar texto do LLM e do servidor, ela é classificada como determinística. No código atual isso não ocorre (os textos do servidor saem como frases inteiras, depois de a geração parar), mas fica registrado.
5. **Texto cortado por marcação:** um pedaço do LLM cortado por `cortar_marcacoes` (chamada imitada no texto) conta como devolvido. Não muda a origem das frases entregues, porque o corte encerra a fala.
6. **R7 por WAV:** o E2 fala em "turno de texto", mas o `scripts.cliente_ws` só envia áudio. O turno do R7 é um WAV fixo de `$EXP`, com o tablet `bateria`.
7. **Corrida vigia × coordenador:** `passo_vigia` grava `desligada_por_conflito` sem a trava de restauração. Uma recuperação do coordenador em curso no mesmo instante pode ter o terminal sobrescrito pela vigia. O efeito é sempre conservador (produção desligada).
8. **Aviso ao coordenador:** continua só pelo journal e pelo `$EXP/ALERTA`.
9. **Pendências humanas sem mudança:** selo da bateria V; revisão e imagens da F1 (AU8); AU4, AU9 e AU10.

## 7. Proposta de ensaio operacional controlado para o Checkpoint B

Cada etapa depende de autorização expressa e pode parar sem efeito na produção até a etapa 4.

| Etapa | O que | Produção | GPU | Autorização |
| --- | --- | --- | --- | --- |
| E0 | `verificar_exclusividade --modo inicio` real, só leitura (`is-active` das duas unidades do SciTech e `nvidia-smi`), comparado à leitura manual | no ar | não | uso real do `is-active` (2º parecer), AU11 |
| E1 | coletor real por 120 s em repouso: frequência obtida da GPU a 5 Hz e dos processos a 1 e 5 Hz, lacunas e timeouts | no ar | só leitura | AU11 |
| E2 | supervisão de teste, sem a janela: `pegasus-sup-teste` com `sleep`, timer de 60 s, conferência de nomes, `--collect`, `Restart=no` e parada pelo R8 | no ar | não | AU10 |
| E3 | ensaio da janela **sem inferência**: R0 completo, R2, roteiro vazio, R5, R6 e R7 com o turno de teste; meta de ≤ 10 min de indisponibilidade | parada | não | AU5, AU10 |
| E4 | ensaio com a B1 experimental (como no plano, §2.2): subir; `SIGTERM` de propósito (trap); conferir R5, R6 e R7; repetir com a guarda em 5 min; `restaurar --coordenador` a partir de um `nao_restaurada` provocado pelo hash de um arquivo de teste em `$EXP` (nunca da produção) | parada | sim, só o vLLM experimental | AU5, AU6, AU10, AU11 |

**Critérios de parada:** qualquer `nao_restaurada` ou `desligada_por_conflito` inesperado; R7 diferente de `sucesso`; frequência da GPU abaixo de 4 Hz ou lacunas acima de 1%; qualquer sinal de atividade do SciTech (o ensaio para e a produção fica como a verificação mandar).

**Presença:** operador no terminal durante E3 e E4, com o coordenador avisado do início e do fim de cada janela.

## 8. SciTech Ear

**Confirmo que nenhuma ação foi realizada sobre o SciTech Ear nesta revisão:** nenhum comando, nem o `systemctl is-active` das unidades dele; nenhuma leitura de código, arquivos, configurações, bancos ou logs; nenhuma consulta às APIs dele ou do Ollama; nenhuma busca nas pastas dele. As unidades dele aparecem só como nomes nos dublês dos testes. O `nvidia-smi` foi usado só para listar os processos na GPU, antes e depois dos testes.
