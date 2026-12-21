# Procedimento operacional definitivo: manutenção da P4 (fixação da revisão do 9B)

**Autoria:** Leandro Alexandre Freitas.
**Revisão 4, 2026-12-21 (2ª tentativa):** atende ao parecer da 1ª execução (`05b49de`): critério `sem_erros_novos` corrigido (cursor do journal, só o aviso de queda do monitor de saúde da API é tolerado; encerramento do vLLM parado classificado) e commits novos sobre `5b190bc`. A 1ª execução (revisão 3, executor em `9c386ac`) está em [`relatorio_P4.md`](relatorio_P4.md), com o veredito original preservado. A revisão 3 atendeu aos ajustes 2.1 a 2.3 do parecer final pré-P4; a revisão 2 (condicionantes 3.1 a 3.6) está no commit `bf8d647`; a revisão 1, no `92f334d`. A §3.3 do [`checkpoint_B.md`](checkpoint_B.md) fica como histórico.
**Autorização:** manutenção em **23/12/2026, às 22h (horário de Brasília)**, com até **10 min** de indisponibilidade, rollback incluído. Responsável pela exclusividade da GPU (AU4): **Leandro Alexandre Freitas**. A autorização cobre só a P4: não inclui ciclos, benchmarks, E3/E4, downloads, dependências, o painel nem outras mudanças.

## 1. O que muda

**Muda:** só o perfil `servidor/llm/qwen3.5-9b.env`, com `--revision b7b02b9b0e128b5961be3226ce85d71cd52a94a7` no `PEGASUS_LLM_ARGS` e o comentário da revisão. Continuam iguais o modelo, a quantização, o tokenizer, o nome servido (API e painel), a fração de GPU, os demais argumentos, as dependências e as unidades.

| Commit | Branch | Pai | Conteúdo |
| --- | --- | --- | --- |
| `5b190bce3d092c01caa9b3e1c4a25cb573723bca` | `main` (produção hoje; árvore `b9f13d6…`, idêntica à de `05558ce`) | `23feeb4` | base da 2ª tentativa |
| `fc3c4bf8c29d1f597b2294e538a57739eb8c53df` | `manutencao/p4b-revisao-9b` | `5b190bc` | P4, 2ª tentativa (só o perfil; mesmo conteúdo do `23feeb4`) |
| `d69aa90d6a30ccde2ff9c4bc737aed081644b542` | `manutencao/p4b-reversao` | `fc3c4bf` | reversão (árvore `b9f13d6…`, idêntica à base) |

1ª tentativa, preservada no histórico: `05558ce` → `23feeb4` (P4) → `5b190bc` (reversão). A `main` foi levada de `05558ce` a `5b190bc` por fast-forward, sem force-push, reset nem rebase.

O `refs/main` do cache aponta para `b7b02b9b`, e as duas configurações resolvem para o mesmo snapshot (§7). A revisão carregada **originalmente** continua sem prova, e isso fica registrado em todos os resultados (§6).

## 2. Executor

A manutenção roda pelo `scripts/manutencao_p4.py`, testado no simulador (`testes/test_manutencao_p4.py`, 51 casos). As condicionantes ficam no código, e não só neste texto:

| Condicionante | Como é atendida |
| --- | --- |
| **3.1** Sem `pegasus-ligar`/`pegasus-status`; só as unidades necessárias; busca preservada | Só o `pegasus-llm` é parado e iniciado (`systemctl --user stop/start pegasus-llm`). A `pegasus-api` e a `pegasus-busca` **não são tocadas**: a API lê o `PEGASUS_MODELO`, que não muda, e volta a ver o LLM sozinha em ~2 s. Por isso o procedimento reinicia menos do que a revisão 1, que também reiniciava a API. As verificações usam só `/health` (8101), `/v1/models`, `/status` (8100), `systemctl show` das unidades do Pegasus, o journal delas e o `nvidia-smi` da exclusividade. O critério `api_e_busca_preservadas` exige o mesmo MainPID e a mesma execução das duas |
| **3.2** Exclusividade antes de cada subida, logo depois e durante a espera; memória livre não autoriza | Exclusividade em modo `restauracao` (na 5090, só processos das unidades da produção; memória livre nunca entra): antes de parar; antes de subir; **a cada consulta** da espera do `/health` (5 s); logo depois dele; **a cada consulta da espera da API**; **antes de cada teste funcional** e depois deles; **a cada 5 s da espera do painel** (2.3). Cada consulta vai para `exclusividade.jsonl`. CONFLITO ou INCONCLUSIVO antes de parar: a manutenção não começa e nada é tocado. Depois: **contenção** (§5), sem nova tentativa, e o coordenador é avisado. Nada é feito sobre processos alheios |
| **3.3 e 2.1** Limite antecipado; prazo global com relógio monotônico; reserva explícita para o rollback | **Prazo global** de 600 s de indisponibilidade, medido no relógio monotônico. **Reserva do rollback** = pior caso dele, 430 s (§6). A fase da P4 tem só o restante, **170 s** desde a parada, e cada passo é limitado pelo menor entre o próprio limite e o que resta da fase: parada até 100 s (o `TimeoutStopSec` é 90 s), checkout local até 15 s, start até 15 s, `/health` até 120 s (41 a 70 s medidos), API até 30 s. Unidade que sai da subida ou é **reiniciada pelo systemd** (`NRestarts` > 0): falha imediata. Limite estourado ou validação reprovada **disparam o rollback na hora**. **Commits locais antes da interrupção:** o `fetch` das duas branches e a conferência dos dois commits (presentes no repositório, pai, branch, só o perfil; a reversão devolve exatamente o hash do perfil original) acontecem antes da parada; depois dela nada usa a rede |
| **3.4** Rollback comparado com o registro original; desconhecido reprova | `registrar` grava o estado completo antes. Cada troca é validada por `comparar` contra ele (§5): 17 verificações de estado, 4 funcionais e o painel. Qualquer valor ausente reprova. A incerteza da revisão original vai em cada resultado |
| **3.5** Só os commits revisados; checkout conferido | Antes da parada (`preparacao.json`): checkout em `5b190bc` e limpo; `fetch` só das duas branches; cada commit igual ao da branch, presente localmente, filho direto do pai e alterando só o perfil. Aplicação por `git merge --ff-only <hash>`. Nada da `main` além do original |
| **3.6** `validar_p4 antes --sem-pedidos` com a revisão já fixada | Opção `--revisao-esperada <commit>`. A linha de base de uma janela futura exige a revisão, em vez de recusá-la (teste `test_3_6_linha_de_base_com_a_revisao_ja_fixada`) |

## 3. Aviso prévio (AU5)

- **Até 22/12, às 22h:** aviso aos responsáveis pelos tablets e ao responsável pelo painel. O texto está na §6 do [`verificacoes_pre_P4.md`](verificacoes_pre_P4.md), com "até 10 minutos".
- **23/12, às 21h30:** lembrete aos mesmos destinatários.
- **No fim:** aviso de conclusão ou de rollback.
- Os envios (destinatário, horário) entram no relatório final.
- Sem a confirmação do responsável pelo painel, a manutenção não começa.

## 4. Passos

Variáveis: `EXP=/data/projects/leandro/robo-pegasus-experimentos`, `M=$EXP/ensaios/P4/manutencao`, `PY=$EXP/venvs/base/bin/python`. Os comandos rodam em `cd $EXP/repo/experimentos/selecao_llm` com `PYTHONPATH=$EXP/repo/servidor`. O clone experimental deve estar no commit deste procedimento.

| # | Quando | Comando | Critério para seguir |
| --- | --- | --- | --- |
| 1 | 21h45 | `git -C $EXP/repo rev-parse HEAD` | o commit do branch experimental registrado no relatório |
| 2 | 21h50 | `curl -s 127.0.0.1:8100/status` (só `sessoes.total`) | 0 tablets; senão, esperar até 22h15 ou adiar |
| 3 | 21h55 | `$PY -m scripts.manutencao_p4 registrar --saida $M` | código 0: registro completo, checkout em `5b190bc`, exclusividade LIVRE, cursores do journal do `pegasus-llm` e da `pegasus-api` gravados |
| 4 | 22h00 | `$PY -m scripts.validar_p4 antes --saida $M` | `ok: true`: linha de base funcional (3 pedidos, turno de teste) |
| 5 | 22h02 | `$PY -m scripts.manutencao_p4 aplicar --saida $M`. O processo fica supervisionando (exclusividade a cada 5 s) até a confirmação do painel, por até 15 min | o código e `$M/estado.json` (tabela abaixo) |
| 6 | quando o `aplicar` chegar à espera do painel | Responsável pelo painel: um pedido normal; em outro terminal, `$PY -m scripts.manutencao_p4 painel --saida $M --resultado ok\|falha` | `ok` → o `aplicar` termina com `p4_aprovada`. `falha` → o `aplicar` faz o rollback sozinho e espera de novo o painel, agora para o rollback (repetir este passo) |
| 7 | só com `*_aguardando_painel` (sem resposta em 15 min) | Coordenador decide: `painel` não altera mais o estado; para reverter, `$PY -m scripts.manutencao_p4 reverter --saida $M` | — |
| 7a | contenção (4 ou 5) | avisar o coordenador na hora; nada mais é tentado | — |
| 8 | fim | `$PY -m scripts.validar_p4 depois --saida $M` (só com a P4 no ar); `$PY -m scripts.conferir_ciclo orcamento --manutencao $M/tempos_p4.txt > $M/orcamento.json` | registro da revisão carregada; orçamento recalculado com o tempo medido |
| 9 | Mac | `git push origin <HEAD da produção>:main`: `fc3c4bf` se aprovada, `d69aa90` se revertida. É sempre fast-forward sobre `5b190bc` | a `main` igual à produção, sem nada além dos commits revisados |
| 10 | Mac | Evidências para `auditoria/evidencias_ensaios/P4/manutencao/`, `SHA256SUMS`, relatório final | aguardar o parecer do auditor |

**Estados finais** (`estado.json`, que traz o estado, o código, os serviços lidos no fim e `coerente`, a conferência entre o estado registrado e os serviços):

| Código | Estado | Serviços no fim |
| --- | --- | --- |
| 0 | `p4_aprovada` | as três unidades no ar, P4 carregada, painel confirmado |
| 1 | `rollback_aprovado` | as três no ar na configuração original, validada contra o registro e confirmada no painel |
| 2 | `rollback_reprovado` | ou o original subiu e a validação ou o painel falhou (LLM **no ar**, configuração original), ou o original não subiu (LLM **parado com confirmação**); `servicos` diz qual. Coordenador |
| 3 | `nao_iniciada` | nada foi tocado (pré-condição, commit, rede ou exclusividade antes da parada) |
| 4 | `contencao_por_conflito` | `pegasus-llm` e `pegasus-api` parados, com confirmação de que nenhum PID deles ficou na 5090; busca no ar. Coordenador na hora |
| 5 | `contencao_sem_confirmacao` | a parada de contenção não se confirmou. Coordenador na hora, com urgência |
| 10 | `p4_aguardando_painel` | P4 no ar, validada; sem resposta do painel no limite |
| 11 | `rollback_aguardando_painel` | original no ar, validado; sem resposta do painel no limite |

## 5. Critérios de sucesso e de rollback

A **P4 está aprovada** quando o `manutencao_p4` dá `aprovado`, ou seja, quando todos os itens abaixo são verdadeiros:

1. **Configuração e hashes:**
   - checkout em `fc3c4bf`, limpo;
   - `llm.env` com o mesmo destino;
   - hash do perfil igual ao do commit;
   - todos os outros arquivos do registro com o mesmo hash (`pegasus.env` só pelo hash, unidades, perfis, `vllm_serve.py`);
   - `refs` dos modelos iguais.
2. **Modelo servido:**
   - `/v1/models` com o mesmo id;
   - os argumentos do vLLM (execução atual) iguais aos originais, exceto `revision` igual ao commit;
   - a linha do engine com `revision` e `tokenizer_revision` iguais ao commit;
   - revisão comprovada (`args_revision`);
   - cache KV com o número de tokens a ±5% do original.
3. **Unidades e processos:**
   - as três unidades `active`;
   - API e busca com o mesmo MainPID e a mesma execução;
   - `pegasus-llm` estável (MainPID e `NRestarts = 0` iguais aos do instante em que ficou pronto);
   - exclusividade LIVRE com o mesmo número de processos na 5090.
4. **VRAM:** por unidade (LLM e API), a ±5% do original.
5. **API:** `/status` com `llm.disponivel`, a mesma versão de protocolo e o mesmo modo de ativação.
6. **Erros** (critério `sem_erros_novos`, corrigido pelo parecer da 1ª execução): as linhas novas são as que vêm **depois do cursor do journal** gravado no registro original.
   - Execução nova do LLM: nenhuma linha `ERROR`/`Traceback`/`CRITICAL`.
   - API: cada linha de erro nova reprova, **exceto** o aviso `pegasus.saude: LLM fora do ar; tablets em desconectado` quando, ao mesmo tempo, (a) a mensagem é exatamente essa; (b) vem da execução (InvocationID) e do processo (PID) da API registrados no original; (c) cai numa interrupção comandada pelo executor (`*_parada` até `*_restaurada`, com 1 s de tolerância pela resolução dos marcos); (d) é a única daquela interrupção; (e) tem, na mesma interrupção, a linha `pegasus.saude: LLM de volta; tablets liberados`. Cada linha tolerada é listada em `tolerados`; os logs não são alterados.
   - Execução encerrada do LLM: linhas no intervalo de uma parada pedida pelo executor (InvocationID e MainPID gravados antes do `stop`, em `encerramentos.jsonl`) são **não bloqueantes** só com a assinatura completa do encerramento (todas do processo HTTP parado, com `AsyncLLM output_handler failed` e `EngineDeadError`) e ficam listadas em `nao_bloqueantes`. Não há exceção genérica para o `EngineDeadError`: fora da parada (operação normal), na execução nova ou sem a assinatura completa, reprova.
   - Cursor ausente ou journal ilegível reprova.
7. **Funcionais:**
   - pedidos de texto, ferramenta (chamada extraída) e imagem sintética corretos;
   - turno de teste pela API, registrado como teste.
8. **Painel:** pedido normal respondido, confirmado pelo responsável.

**Rollback imediato** acontece em qualquer destes casos:
- parada ou subida fora do limite;
- unidade que sai da subida ou é reiniciada pelo systemd;
- API que não vê o LLM em 30 s;
- qualquer item de 1 a 7 reprovado;
- o painel respondendo `falha`.

O rollback é a mesma troca, agora para `d69aa90`, com os mesmos limites e a mesma exclusividade. Se a falha veio antes do checkout mudar, o original é só reiniciado.

**Rollback bem-sucedido:** os mesmos 8 grupos, comparados com o registro original. O esperado é o perfil com o hash original, nenhuma revisão nos argumentos e o engine igual ao original (`main`, `main`), e o painel confirmado. Assim a configuração anterior fica restaurada, inclusive a mesma incerteza sobre a revisão.

**Rollback reprovado** (código 2): se o original subiu e só a validação ou o painel falhou, ele fica no ar (é a configuração de antes da manutenção; pará-lo só aumentaria a indisponibilidade). Se o original não subiu, o `pegasus-llm` é parado com confirmação. Nos dois casos o `estado.json` registra os serviços como estão, e o coordenador decide.

**Contenção** (conflito ou exclusividade inconclusiva em qualquer momento depois do começo; códigos 4 e 5): é a medida já autorizada, só sobre o Pegasus. Param o `pegasus-llm` **e a `pegasus-api`**, porque o Whisper da API também ocupa a 5090 (2,4 GB) mesmo com o LLM parado, e confirma-se que nenhum PID deles ficou na GPU. A busca não usa GPU e fica. Nada é feito sobre o SciTech Ear; o coordenador é avisado na hora. A segurança vem antes do prazo.

## 6. Orçamento de tempo (3.3 e 2.1)

Prazo global de indisponibilidade de **600 s**, no relógio monotônico, dividido em duas fases:

| Fase | Prazo | Composição |
| --- | --- | --- |
| Reserva do rollback | **430 s** | parada 100 + checkout 15 + start 15 + `/health` 120 + API 30 + 2 voltas de verificação de 75 s (pior caso de uma consulta de exclusividade, com os timeouts do `systemctl` e do `nvidia-smi`) |
| Fase da P4 | **170 s** (600 − 430) | parada, checkout, start, `/health` e API, cada um limitado pelo menor entre o próprio limite e o que resta da fase. Uma parada de 90 s deixa 80 s para a subida, e o rollback começa a tempo |

| Caminho | Pior caso, sem LLM | Típico (pelas medidas) |
| --- | --- | --- |
| P4 aprovada | ≤ 170 s | ~50 s (parada ~1 s, subida ~45 s) |
| P4 falha na subida → rollback | ≤ 170 + 430 = **600 s** | ~3 min |
| P4 reprovada na validação ou no painel → rollback | ≤ 170 + 430 = **600 s** (a validação e o painel correm com o LLM no ar) | ~2 min |

**Os 10 minutos não são garantia absoluta.** O prazo é conferido antes de cada passo, e cada comando tem timeout. Mas uma consulta já em curso (até ~75 s no pior caso de exclusividade) pode passar do fim da fase. E o rollback não é abortado por prazo: restaurar a configuração original vem antes de cumprir o tempo. Qualquer excesso aparece na indisponibilidade medida.

O orçamento é recalculado com os marcos medidos em `tempos_p4.txt`: `producao_parada`, `producao_restaurada`, `rollback_parada`, `rollback_restaurada`. Indisponibilidade aberta (contenção, rollback sem restauração) impede o cálculo e vai ao relatório como tal.

## 7. Viabilidade da recuperação (demonstrada sem reiniciar a produção)

| Evidência | Resultado | Arquivo |
| --- | --- | --- |
| Reversão pronta | o commit `d69aa90` tem a árvore idêntica à da `main` `5b190bc` (e à de `05558ce`); a 1ª tentativa demonstrou o rollback em produção (51 s sem LLM) | `git rev-parse d69aa90^{tree}` = `b9f13d6…` |
| As duas configurações resolvem offline (CPU, `HF_HUB_OFFLINE=1`, `local_files_only`) | `main` → `b7b02b9b`; revisão → `b7b02b9b` (o mesmo snapshot) | `viabilidade/resolucao_e_argumentos.txt` |
| O vLLM 0.33 aceita as duas linhas de comando | a única diferença é `revision`; modelo, nome servido e fração iguais | idem |
| O cache da produção não muda | 0 arquivos alterados no `modelos/hub` | idem |
| Execuções reais do `pegasus-llm` desde 01/12 | 12 subidas, de 41 a 70 s (mediana 43 s); 14 paradas, mediana 1 s e máximo 90 s; API: 58 subidas, de 1 a 4 s. 11 registros de falha, todos em dias de mudança de configuração (16/12: memória do cache KV ao ligar a visão) | `viabilidade/subidas_anteriores.txt`, `subidas_resumo.txt` |
| A execução atual da produção | 0 linhas de erro no `pegasus-llm` e na `pegasus-api` | relatório desta revisão |
