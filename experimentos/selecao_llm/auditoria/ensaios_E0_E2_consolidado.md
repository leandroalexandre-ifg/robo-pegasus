# Ensaios E0, E1 e E2: relatório consolidado

Autoria: Leandro Alexandre Freitas. Data: 2026-12-21.

**Atualização:** P1 a P3 corrigidas e a E2 revalidada em [`encerramento_preparacao.md`](encerramento_preparacao.md), que também traz a matriz atualizada, a proposta para a P4 e o plano da 1ª janela.
Branch: `experimentos/selecao-llm`. Para deliberação do auditor.

Relatórios de cada ensaio:

- [`ensaios_E0_E1.md`](ensaios_E0_E1.md), com o adendo da correção da análise de lacunas;
- [`ensaio_E2.md`](ensaio_E2.md).

Evidências em [`evidencias_ensaios/`](evidencias_ensaios/), conferíveis pelos arquivos `SHA256SUMS` (E0 e E1) e `SHA256SUMS_E2`.

## 1. Síntese

| Ensaio | Situação | Parecer anterior | Resultado |
| --- | --- | --- | --- |
| E0: exclusividade | concluído | aprovado | LIVRE nas 3 execuções, igual à leitura manual |
| E0: processos por cgroup | concluído | aprovado | PIDs reconhecidos pelos cgroups reais em `app.slice` |
| E0: revisão do modelo | concluído | **pendente** | não comprovável: o log registra `revision=main`, não um commit |
| E1: coletor | concluído | aprovado | 4,99 Hz (GPU e processos) e 1,00 Hz (`/metrics`), 0 perdas |
| E1: sobrecarga | concluído | satisfatório | 5% de um núcleo, 39 MB, sem efeito na latência da API |
| E1: integridade temporal | corrigido (`de779e2`, `a766f73`) | aprovado | 0 lacunas nas 3 fontes, com o limite por fonte |
| E2: systemd-run | **concluído, com 2 achados** | a deliberar | todas as propriedades e os dois cenários verificados; o timer atrasa e o R8 não confirma |

**E3 e E4 não foram iniciados.**

## 2. Continuidade da produção

Os retratos do `scripts/estado_servidor.sh` foram tirados antes e depois de cada ensaio e de cada execução da E2. Do início da E0 (09:41) ao fim da E2 (16:34 UTC), todos são idênticos, fora a data e o commit do clone experimental:

| Item | Valor constante |
| --- | --- |
| `pegasus-llm` / `pegasus-api` / `pegasus-busca` | `active/running`, MainPID 2828499 / 2934072 / 2816844, `NRestarts=0`, mesmo instante de ativação (nenhum reinício) |
| RTX 5090 | 17.613 MiB; processos 2828858 (15.196 MiB) e 2934072 (2.402 MiB), só do Pegasus |
| Checkout da produção | `05558ce`, 0 alterações |
| Freeze do `.venv` | `0c9707c2b17ebefa` |
| Configurações (sha256) | `pegasus.env` `9a5d9888…`, `llm.env` → `qwen3.5-9b.env` `4bfdfbea…`, `searxng.env` `e6a9c849…`, unidades `pegasus-*` sem mudança |
| API | `/status` HTTP 200 |
| Unidades e processos experimentais ao final | 0 |

Não houve nenhuma ação no SciTech Ear além do `systemctl --user is-active` das duas unidades e do `nvidia-smi`. Os dois sempre deram `inactive` e nenhum processo dele na 5090.

## 3. Matriz de rastreabilidade

### 3.1 Condições do coordenador (autorização de E0 a E2)

| # | Condição | Evidência | Situação |
| --- | --- | --- | --- |
| 1 | Sequencial, validando cada etapa | E0 → E1 → (correção) → E2; retratos entre as etapas | atendida |
| 2 | Produção operacional | §2 | atendida |
| 3 | Nada no SciTech Ear | só as verificações passivas autorizadas | atendida |
| 4 | Sem modelos experimentais nem carga na GPU | GPU constante (§2); testes com `CUDA_VISIBLE_DEVICES=` | atendida |
| 5 | Revisão carregada na E0, sem `--aceitar-…` | `E0/log_llm.txt`, `E0/cache_modelo.txt` | atendida; revisão **não comprovada** |
| 6 | Frequências, perdas e impactos na E1 | `E1/coleta/resumo.json`, `E1/resumo_corrigido.json`, `E1/time.txt`, `E1/status_*.txt` | atendida |
| 7 | Unidades temporárias e remoção completa na E2 | `limpeza_final` das 3 execuções; retratos `depois*` | atendida |
| 8 | Parar diante de imprevisto | E1 parada (lacunas); E2 parada na execução 2 (systemd) | atendida |
| 9 | Estado antes e depois de cada ensaio | `antes*.txt` e `depois*.txt` | atendida |
| 10 | Relatório para nova auditoria | este documento | atendida |

### 3.2 Condicionantes do auditor para a E2

| Condicionante | Evidência (`evidencias_ensaios/E2/`) | Situação |
| --- | --- | --- |
| 1. `systemd-run --user` real | `execucao2`, `execucao3` | verificado |
| 1. Nomes `pegasus-sup-teste-*` exclusivos | ids `4316af`, `71665f`, `bdd138` | verificado |
| 1. Timer de 60 s | `OnActiveUSec=1min`, mas **disparo aos 87,5 s** | verificado, com o **achado 1** |
| 1. `--collect` | `CollectMode=inactive-or-failed`; unidades `not-found` depois de paradas | verificado |
| 1. `Restart=no` | propriedades | verificado |
| 1. Diretório de trabalho | propriedades e marcadores | verificado |
| 1. Interpretador absoluto | `ExecStart path=` e `sys.executable` | verificado |
| 1. Disparo natural | `execucao2/marcador_guarda1.json` | verificado |
| 1. Cancelamento antecipado | `execucao3`: nenhum disparo em 80 s | verificado |
| 1. Só comandos inofensivos | marcador e `sleep` | verificado |
| 2. Sem a máquina de estados completa nem callbacks reais | só `_transitoria` e `encerrar_supervisao` | atendida |
| 2. R8 só sobre as unidades de teste | nomes de teste; o R8 recusa nomes fora do prefixo (`test_r8_*`) | atendida, com o **achado 2** |
| 2. Sem tocar estado, travas ou alertas de uma janela real | alertas só em `execucaoN/exp/ALERTA`; `janela_estado.json` inexistente | atendida |
| 2. Limpeza pelos nomes exatos | `resultado.json` (`comandos`) | atendida |
| 3. Estado antes e depois (serviços, GPU, checkout, hashes, API, remanescentes) | `antes*.txt` e `depois*.txt` | atendida, com o **achado 3** na contagem |
| 4. Interrupção | execução 2 interrompida | atendida |
| 5. Restrições absolutas | §2 | atendidas |
| 6. Revisão do modelo | sem reinício e sem `--aceitar-…` | pendente (§4) |
| 7. Relatório, comandos, evidências, hashes e commit | este documento, `ensaio_E2.md` e `SHA256SUMS_E2` | atendida |

## 4. Pendências da auditoria

| # | Pendência | Origem | Proposta | Bloqueia |
| --- | --- | --- | --- | --- |
| P1 | **Timer com `AccuracySec=1min`**: a guarda pode disparar até 60 s depois do prazo | E2, achado 1 | `--timer-property=AccuracySec=1s` na guarda; teste do comando e nova verificação do disparo natural | B |
| P2 | **O R8 não confirma a parada de unidades transitórias descarregadas.** `stop` sai com 5 e `is-active` com 4 (systemd 255), códigos que `estados_individuais` trata como ilegíveis. Isso vale nos dois caminhos (guarda e fluxo principal) e também na conferência das `pegasus-exp-*` paradas na restauração. O efeito é seguro (bloqueia), mas impede o uso normal. | E2, achado 2 | Conferir unidades transitórias por `systemctl show -p LoadState,ActiveState`, com `not-found`/`inactive` contando como parada; aceitar o código 5 do `stop` só se a conferência seguinte mostrar a unidade descarregada. Regra atual mantida para as unidades da produção. Testes com os códigos 4 e 5 e nova E2 (os dois cenários). | B |
| P3 | A contagem de processos do `estado_servidor.sh` se conta a si mesma | E2, achado 3 | Contar pelas unidades e pelos cgroups | B (evidência) |
| P4 | **Revisão do modelo da produção não comprovada.** Indício: `refs/main` = `b7b02b9b…` desde 07/12, antes da subida de 16/12; há 2 snapshots no cache. | E0 | A produção continua como está: sem reiniciar e sem `--aceitar-…`. Nas subidas experimentais, usar o caminho do snapshot (com o commit), mais os hashes e a identificação dos artefatos. Para a janela, o coordenador decide se aceita formalmente a limitação ou a prova na próxima reinicialização programada da produção. | R2 da 1ª janela |
| P5 | Autorizações administrativas AU4 a AU6, AU10 e AU11 do plano operacional, §5: exclusividade, janelas de indisponibilidade com aviso aos usuários e ao painel, downloads de ~40 GB e licenças, unidades transitórias e o próprio B | plano operacional | decisão do coordenador | B |

## 5. Recomendações para os benchmarks comparativos

Os benchmarks comparativos começam no ponto B: a 1ª janela, com a F1 das 6 configurações (E3), e depois a triagem (E4). Recomendo esta ordem:

1. **Corrigir P1, P2 e P3** numa revisão pequena, só sobre o que os ensaios encontraram, sem funcionalidade nova. Cada uma com teste de regressão que reproduza os códigos e o tempo reais observados, e submetida ao auditor em diff separado.
2. **Repetir só a parte afetada da E2:** disparo natural com `AccuracySec=1s` (tolerância de 2 s) e os dois caminhos do R8 confirmando a parada. Com as mesmas condicionantes e os mesmos retratos.
3. **Decidir P4** antes da janela. Sem isso, a janela para antes do R2, como projetado.
4. **Fazer o ensaio da recuperação real**, já previsto no B, passo 3, como **primeiro** item da 1ª janela, antes de qualquer benchmark. Se o R6 não restaurar como previsto, a janela termina.
5. **Baixar os modelos novos antes da janela** (AU6), para `$EXP/modelos/`, pelo caminho do snapshot com o commit e com os hashes registrados, depois do registro das licenças.
6. **Só então a F1**, em quadrado latino e com a B1 no início e no fim, coletada com o coletor validado na E1. A integridade temporal de cada execução entra no critério de validade.

Até o parecer, nada disso começa: E3 e E4 continuam bloqueados.

## 6. Commits desta etapa

| Commit | Conteúdo |
| --- | --- |
| `7f0adfc` | retrato do servidor (só leitura) |
| `430d367` | E0 e E1 |
| `de779e2`, `a766f73` | limite de lacuna por fonte e reanálise da E1 |
| `9c26391`, `8bb3add`, `0645d84` | script da E2, R8 com nomes de teste, retrato ampliado, correção do ensaio |
| `8af553a` | relatório da E2 (execuções 1 e 2) |
| `6fc5c02` | execução só do cancelamento |
| *(este commit)* | E2 finalizada e este consolidado |

Testes experimentais: 209 passando na CPU, ruff limpo.
