# A2: ajustes do 5º parecer

- **Data:** 2026-12-20.
- **Branch:** `experimentos/selecao-llm`, sem merge na `main`.
- **Commits:** de `af07d68` (auditado) até `897f452`.
- **Ensaios:** E0, E1 e E2 **não foram executados** (aguardam a autorização do coordenador). E3 e E4 continuam bloqueados.

## Resultado

| Suíte (só CPU, clone experimental) | `af07d68` | Agora |
| --- | --- | --- |
| `experimentos/selecao_llm` | 152 passam | **202 passam**, 10 repetições seguidas iguais |
| `servidor` | 1.641 passam | **1.641 passam** (testes existentes ampliados, nenhum novo arquivo) |
| `ruff check` / `format --check` | limpos | limpos |

Produção: `05558ce`, sem modificações, freeze com o mesmo hash (`0c9707c2…`), os três serviços ativos, processos na 5090 iguais antes e depois, nenhuma unidade `pegasus-exp-*` ou `pegasus-sup-*` criada. **SciTech Ear: nenhuma ação**, nem o `is-active` real. As unidades dele só aparecem como nomes nos dublês.

## 1. Correções críticas

| Item | Correção (`scripts/janela.py`) | Testes de regressão (`testes/test_janela.py`) |
| --- | --- | --- |
| 1.1 Impedimento por conflito | CONFLITO ou INCONCLUSIVO visto pela vigia, pelo R6 ou antes de uma inferência grava `impedimento` no estado (`impedir`). Com ele, a recuperação automática faz o R5 e para em `desligada_por_conflito`, e nenhuma inferência inicia. Uma verificação LIVRE depois não o remove; só a recuperação do coordenador remove, com `impedimento_removido` no histórico. | `test_cenario_1_conflito_da_vigia_no_experimento_nunca_termina_restaurado` (reproduz o cenário do auditor), `test_impedimento_sem_terminal_tambem_bloqueia_a_recuperacao_automatica`. O antigo `test_vigia_concorrente_com_o_fim_da_janela` foi substituído por duas ordens controladas: `test_vigia_primeiro_depois_o_fim_da_janela` e `test_fim_da_janela_primeiro_e_vigia_durante_a_subida` |
| 1.2 Desligamento não confirmado | `parar_confirmado`: código do `stop`, estado de cada unidade (`inactive`/`failed`) e nenhum PID que estava no cgroup delas ainda na 5090. PIDs desconhecidos também contam como não confirmado. Novo terminal `desligamento_nao_confirmado`, com alerta e impedimento. Vale no R2, ao desfazer uma subida e na vigia depois da restauração | `test_cenario_2_literal_desligada_por_conflito_so_com_unidades_paradas` (o cenário do auditor: agora o conflito é visto antes de subir, e `desligada_por_conflito` só sai com tudo parado), `test_cenario_2_conflito_depois_da_subida_com_stop_falhando`, `test_r2_nao_confirmado_nao_inicia_experimento`, `test_vigia_depois_da_restauracao_com_stop_falhando_nao_confirma`, `test_pids_desconhecidos_nao_confirmam_o_desligamento` |
| 1.3 Supervisão durante a recuperação | A vigia verifica na recuperação: no R5 no modo `experimento`, no R6 no modo `restauracao` (campo `etapa`). Com conflito, só grava o impedimento. O R6 confere impedimento e exclusividade antes de cada `start` e a cada volta da espera, e desfaz o que subiu. A ação da vigia depois da restauração passou a usar a trava de restauração. O R2 roda sob a trava de operações, e o `cancelar` grava o pedido antes de esperar essa trava: uma guarda que dispara no meio do R2 espera o fim dele, e a janela não passa ao experimento | `test_cenario_3_vigia_na_recuperacao_verifica_no_modo_da_etapa`, `test_cenario_3_conflito_durante_a_espera_da_subida`, `test_cenario_3_guarda_durante_o_r2_espera_e_o_experimento_nao_comeca`, `test_fim_da_janela_primeiro_e_vigia_durante_a_subida` |
| 1.4 Recuperações pendentes | `pendencia_anterior`: nenhuma janela nova com a anterior não encerrada, num terminal recusado, com impedimento, com estado ilegível ou com guarda ou vigia ainda ativas. O estado e o R0 da janela original ficam intactos. O R8 confirma a parada e grava `supervisao_encerrada` | `test_cenario_4_nova_janela_nao_apaga_recuperacao_pendente`, `test_guarda_atrasada_de_janela_anterior_nao_age`, `test_falha_ao_encerrar_a_supervisao_bloqueia_a_proxima_janela`, `test_estado_ilegivel_bloqueia_a_janela` |

**Corridas com ordem controlada:** o simulador ganhou `quando(trecho, função)`, que executa uma ação, inclusive outra thread com `join`, logo antes de um comando dado. Assim, cada teste de corrida fixa a ordem das operações. O único laço de espera (guarda durante o R2) espera uma condição do estado, não um tempo.

## 2. Ajustes operacionais

| Ajuste | Onde |
| --- | --- |
| Checkout, `git status` e `refs` dos modelos conferidos **antes** da subida (e no R7) | `integridade_do_r0`; `test_integridade_do_checkout_conferida_antes_da_subida` |
| Produção confirmada parada e nova verificação de exclusividade antes de **cada** inferência | `iniciar_inferencia`; `test_inferencia_nao_inicia_com_a_producao_ativa`, `test_verificacao_antes_de_cada_inferencia` |
| `--working-directory`, `--setenv=PEGASUS_EXP/PEGASUS_PRODUCAO` (e `CUDA_VISIBLE_DEVICES=` vazio na supervisão), interpretador e comando com caminho absoluto | `_transitoria`, `iniciar_supervisao`; `test_janela_completa_na_ordem_certa`, `test_comando_e_interpretador_precisam_de_caminho_absoluto` |
| Cgroup só da própria unidade, no gerenciador do usuário | `exclusividade.cgroup_da_unidade`; `test_cgroup_que_nao_e_o_da_unidade_e_inconclusivo` (5 casos) |
| R7 sem o `pegasus-status`: estado das unidades restauradas, `/status`, argumentos, modelo, R0 e GPU | `verificacao_funcional`; `test_r7_com_unidade_que_nao_ficou_ativa_e_falha` |
| Turno do R7 correlacionado pela sessão que o cliente abriu (`Conectado: sessão …` → campo `sessao` do registro) | `_turno_registrado`; `test_r7_correlaciona_pela_sessao_do_cliente`, `test_r7_turno_sem_sessao_identificada_e_falha` |
| Revisão do modelo sem prova (carregado pelo nome do repositório, sem `/snapshots/<sha>` no `root` nem nos argumentos): a janela para **antes de desligar** e pede decisão (`--aceitar-revisao-nao-comprovada`) | `revisao_do_modelo`; `test_revisao_nao_comprovada_pede_decisao_antes_de_desligar` |

**Erro meu, achado nesta revisão:** com várias unidades, o `systemctl is-active` sai com 0 quando **pelo menos uma** está ativa. A versão auditada exigia todas ativas para o código 0. Por isso, SciTech parcialmente ativo dava INCONCLUSIVO em vez de CONFLITO: o erro era conservador (nunca dava LIVRE), mas estava errado. A correção está em `exclusividade.codigo_coerente`, usado também pela janela, com o teste `test_uma_unidade_ativa_com_codigo_zero_e_conflito`.

## 3. Integridade experimental

| Ajuste | Onde |
| --- | --- |
| Manifesto da bateria criado com escrita exclusiva (`open("x")`) | `bateria_isolada.rodar` |
| Uma coleta por pasta: pasta vazia, `manifesto.json` exclusivo, id da coleta em cada registro; resumo recusa séries de outra coleta e pasta sem manifesto | `coletor.Gravador`, `conferir_series`; `test_pasta_de_coleta_nao_e_reutilizada`, `test_series_de_outra_coleta_sao_recusadas` |
| NaN, Inf, negativos e uso acima de 100% inválidos; no `/metrics`, ficam ausentes | `ler_linha_gpu`, `ler_prometheus`; `test_numeros_nao_finitos_ou_impossiveis_sao_invalidos`, `test_prometheus_nao_finito_fica_ausente` |
| Frases produzidas, enfileiradas (`tts_start`) e entregues (`tts_end`) no registro instrumentado | `Turno`, `sessao._enviar_frase`; `test_interrupcao_instrumentada_marca_interrompido`, `test_turno_instrumentado_tem_execucao_e_confirmacao` |
| Confirmação do VAD ausente (None) numa prévia não confirmada; 0 só sem prévia | `sessao._execucao`; `test_previa_cancelada_e_registrada_com_a_instrumentacao` |
| Selo das 20 falas em voz e do roteiro (só hashes e nomes), com conferência na entrega; instruções atualizadas | `baterias.selar_voz`, `conferir_selo_voz`; 2 testes com arquivos sintéticos |
| Argumentos das chamadas (antes da F2): JSON, esquema `parameters` da ferramenta oferecida e valores do gabarito (`argumentos`); a F1 só conta a ferramenta certa com argumentos válidos | `bateria_isolada.validar_argumentos`; 9 testes |

Tamanho das baterias e protocolo estatístico: sem mudança.

## 4. Expectativas de testes alteradas

| Teste | Por quê |
| --- | --- |
| `test_vigia_concorrente_com_o_fim_da_janela` → duas ordens controladas | aceitava RESTAURADA depois de um conflito (1.1) |
| `test_vigia_no_experimento_cancela_e_nao_insiste` | o terminal passou de `nao_restaurada` a `desligada_por_conflito`, porque o impedimento prevalece |
| `test_conflito_logo_depois_da_subida_desliga` | o conflito agora é provocado por um comando, porque a exclusividade é verificada antes de cada subida |
| `test_r7_turno_sem_registro_de_teste_e_falha` | a correlação passou do horário para a sessão |
| simulador da janela (cgroups, `python` absoluto, snapshot do modelo, código do `is-active`) e da exclusividade (caminhos de cgroup reais) | interfaces novas e semântica correta do systemd |
| `test_resumo_a_partir_dos_brutos` (coletor) | o resumo exige o manifesto e o id da coleta |

## 5. Limitações

1. **Tudo simulado.** Ficam para a E2 autorizada: nomes e propriedades efetivas das unidades transitórias (`systemctl show` de `WorkingDirectory`, `Environment`, `Restart`, `ExecStart`), o import `-m scripts.janela` a partir do diretório de trabalho e o caminho real do cgroup. A rotina real de recuperação não será executada na E2.
2. **Revisão do modelo:** a produção provavelmente carrega o modelo pelo nome do repositório (`RedHatAI/Qwen3.5-9B-FP8-dynamic`), então a janela vai parar pedindo decisão. Confirmar pelo log do `pegasus-llm` na E0.
3. A vigia roda a cada 30 s: um conflito que surge e some dentro desse intervalo pode passar sem ser visto (o R6 verifica antes de cada subida).
4. Fica sem mudança: o aviso ao coordenador continua só pelo journal e pelo `$EXP/ALERTA`.

## 6. Ensaios preliminares propostos (aguardam autorização)

- **E0:** uma execução de `python -m scripts.exclusividade --modo inicio` (`is-active` das duas unidades do SciTech e `nvidia-smi`, só leitura), comparada à leitura manual; mais a linha `non-default args` do log do `pegasus-llm`, para o item 5.2.
- **E1:** `python -m scripts.coletor --duracao-s 120 --processos-hz 5`, sem carga, com a pasta nova em `$EXP`, para obter as frequências reais (GPU, processos e `/metrics` da produção) e as lacunas.
- **E2:** unidades inofensivas (`pegasus-sup-teste` com `sleep`, timer de 60 s), com `systemctl show` das propriedades efetivas, interpretador, diretório de trabalho e import de um módulo de teste, e parada confirmada. Sem a rotina de recuperação.
