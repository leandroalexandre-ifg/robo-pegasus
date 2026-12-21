# Procedimento operacional definitivo: manutenção da P4 (fixação da revisão do 9B)

**Autoria:** Leandro Alexandre Freitas.
**Revisão 2, 2026-12-21:** atende às condicionantes 3.1 a 3.6 da autorização da P4. A revisão 1 está no commit `92f334d`. A §3.3 do [`checkpoint_B.md`](checkpoint_B.md) fica como histórico.
**Autorização:** manutenção em **23/12/2026, às 22h (horário de Brasília)**, com até **10 min** de indisponibilidade, rollback incluído. Responsável pela exclusividade da GPU (AU4): **Leandro Alexandre Freitas**. A autorização cobre só a P4: não inclui ciclos, benchmarks, E3/E4, downloads, dependências, o painel nem outras mudanças.

## 1. O que muda

**Muda:** só o perfil `servidor/llm/qwen3.5-9b.env`, com `--revision b7b02b9b0e128b5961be3226ce85d71cd52a94a7` no `PEGASUS_LLM_ARGS` e o comentário da revisão. Continuam iguais o modelo, a quantização, o tokenizer, o nome servido (API e painel), a fração de GPU, os demais argumentos, as dependências e as unidades.

| Commit | Branch | Pai | Conteúdo |
| --- | --- | --- | --- |
| `05558ce2d4eb883974521f5fb68479bf439a87c7` | `main` (produção hoje) | — | original |
| `23feeb43c8682b140b7c74b3203ec0f05eba0021` | `manutencao/p4-revisao-9b` | `05558ce` | P4 (só o perfil) |
| `5b190bce3d092c01caa9b3e1c4a25cb573723bca` | `manutencao/p4-reversao` | `23feeb4` | reversão (o perfil volta a ser idêntico ao de `05558ce`) |

O `refs/main` do cache aponta para `b7b02b9b`, e as duas configurações resolvem para o mesmo snapshot (§7). A revisão carregada **originalmente** continua sem prova, e isso fica registrado em todos os resultados (§6).

## 2. Executor

A manutenção roda pelo `scripts/manutencao_p4.py`, testado no simulador (`testes/test_manutencao_p4.py`, 13 casos). As condicionantes ficam no código, e não só neste texto:

| Condicionante | Como é atendida |
| --- | --- |
| **3.1** Sem `pegasus-ligar`/`pegasus-status`; só as unidades necessárias; busca preservada | Só o `pegasus-llm` é parado e iniciado (`systemctl --user stop/start pegasus-llm`). A `pegasus-api` e a `pegasus-busca` **não são tocadas**: a API lê o `PEGASUS_MODELO`, que não muda, e volta a ver o LLM sozinha em ~2 s. Por isso o procedimento reinicia menos do que a revisão 1, que também reiniciava a API. As verificações usam só `/health` (8101), `/v1/models`, `/status` (8100), `systemctl show` das unidades do Pegasus, o journal delas e o `nvidia-smi` da exclusividade. O critério `api_e_busca_preservadas` exige o mesmo MainPID e a mesma execução das duas |
| **3.2** Exclusividade antes de cada subida, logo depois e durante a espera; memória livre não autoriza | Exclusividade em modo `restauracao` (na 5090, só processos das unidades da produção; memória livre nunca entra): antes de parar; antes de subir; **a cada consulta** da espera (5 s); logo depois do `/health`. CONFLITO ou INCONCLUSIVO antes de parar: a manutenção não começa e nada é tocado. Depois da parada: o `pegasus-llm` fica parado, sem nova tentativa, e o coordenador é avisado. Nada é feito sobre processos alheios |
| **3.3** Limite antecipado, com o rollback dentro dos 10 min | Limites tirados das execuções reais desde 01/12: parada até 120 s (mediana 1 s; o máximo de 90 s é o próprio `TimeoutStopSec`); subida até o `/health` até **120 s** (41 a 70 s medidos); a API vê o LLM em até 30 s. Unidade que sai da subida ou é **reiniciada pelo systemd** (`NRestarts` > 0): falha imediata. Qualquer limite estourado ou validação reprovada **dispara o rollback na hora** (§4) |
| **3.4** Rollback comparado com o registro original; desconhecido reprova | `registrar` grava o estado completo antes. Cada troca é validada por `comparar` contra ele (§5): 17 verificações de estado, 4 funcionais e o painel. Qualquer valor ausente reprova. A incerteza da revisão original vai em cada resultado |
| **3.5** Só os commits revisados; checkout conferido | Antes de cada troca: checkout no pai esperado e limpo; `fetch` só da branch; o commit dela igual ao revisado, filho direto do pai e alterando só o perfil. Aplicação por `git merge --ff-only <hash>`. Nada da `main` além do original |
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
| 3 | 21h55 | `$PY -m scripts.manutencao_p4 registrar --saida $M` | código 0: registro completo, checkout em `05558ce`, exclusividade LIVRE |
| 4 | 22h00 | `$PY -m scripts.validar_p4 antes --saida $M` | `ok: true`: linha de base funcional (3 pedidos, turno de teste) |
| 5 | 22h02 | `$PY -m scripts.manutencao_p4 aplicar --saida $M` | código **10** (P4 no ar, aguardando o painel). **1**: rollback feito e validado. **2**: produção sem LLM (conflito ou falha); avisar o coordenador. **3**: nada foi tocado (pré-condição) |
| 6 | logo depois | Responsável pelo painel: um pedido normal do painel; `$PY -m scripts.manutencao_p4 painel --saida $M --resultado ok\|falha` | `ok` → código 0 (aprovado). `falha` → passo 7 |
| 7 | só se o painel falhar | `$PY -m scripts.manutencao_p4 reverter --saida $M`; depois o passo 6 de novo, sobre o rollback | rollback validado |
| 8 | fim | `$PY -m scripts.validar_p4 depois --saida $M` (só com a P4 no ar); `$PY -m scripts.conferir_ciclo orcamento --manutencao $M/tempos_p4.txt > $M/orcamento.json` | registro da revisão carregada; orçamento recalculado com o tempo medido |
| 9 | Mac | `git push origin <HEAD da produção>:main`: `23feeb4` se aprovada, `5b190bc` se revertida. É sempre fast-forward sobre `05558ce` | a `main` igual à produção, sem nada além dos commits revisados |
| 10 | Mac | Evidências para `auditoria/evidencias_ensaios/P4/manutencao/`, `SHA256SUMS`, relatório final | aguardar o parecer do auditor |

## 5. Critérios de sucesso e de rollback

A **P4 está aprovada** quando o `manutencao_p4` dá `aprovado`, ou seja, quando todos os itens abaixo são verdadeiros:

1. **Configuração e hashes:**
   - checkout em `23feeb4`, limpo;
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
6. **Erros:** nenhuma linha `ERROR`/`Traceback`/`CRITICAL` na execução nova do LLM, e nenhuma nova na execução da API.
7. **Funcionais:**
   - pedidos de texto, ferramenta (chamada extraída) e imagem sintética corretos;
   - turno de teste pela API, registrado como teste.
8. **Painel:** pedido normal respondido, confirmado pelo responsável.

**Rollback imediato** acontece em qualquer destes casos:
- parada ou subida fora do limite;
- unidade que sai da subida ou é reiniciada pelo systemd;
- API que não vê o LLM em 30 s;
- qualquer item de 1 a 7 reprovado;
- o painel falhando (pelo passo 7).

O rollback é a mesma troca, agora para `5b190bc`, com os mesmos limites e a mesma exclusividade. Se a falha veio antes do checkout mudar, o original é só reiniciado.

**Rollback bem-sucedido:** os mesmos 8 grupos, comparados com o registro original. O esperado é o perfil com o hash original, nenhuma revisão nos argumentos e o engine igual ao original (`main`, `main`), e o painel confirmado. Assim a configuração anterior fica restaurada, inclusive a mesma incerteza sobre a revisão.

**Sem restauração** (código 2: conflito, ou rollback que não sobe): o `pegasus-llm` fica parado, o coordenador é avisado, e nada mais é tentado sem nova decisão. A segurança vem antes do prazo.

## 6. Orçamento de tempo (3.3)

| Caminho | Pior caso, sem LLM | Típico (pelas medidas) |
| --- | --- | --- |
| P4 aprovada | parada 120 s + checkout + subida 120 s + API 30 s ≈ **4,6 min** | ~1 min (parada ~1 s, subida ~45 s) |
| Subida da P4 falha → rollback | 120 + 120 + (parada 120 + subida 120 + API 30) ≈ **8,5 min** | ~3 min |
| Validação da P4 reprovada → rollback | 4,6 + 4,6 ≈ **9,2 min** (a validação roda com o LLM no ar) | ~2 min |

Os três caminhos cabem nos 10 min. O orçamento total da AU5 é recalculado com os marcos medidos (`tempos_p4.txt`: `producao_parada`, `producao_restaurada`, `rollback_parada`, `rollback_restaurada`). Indisponibilidade aberta impede o cálculo.

## 7. Viabilidade da recuperação (demonstrada sem reiniciar a produção)

| Evidência | Resultado | Arquivo |
| --- | --- | --- |
| Reversão pronta | o commit `5b190bc` deixa o perfil idêntico ao da `main` `05558ce` | `git diff main manutencao/p4-reversao` vazio no perfil |
| As duas configurações resolvem offline (CPU, `HF_HUB_OFFLINE=1`, `local_files_only`) | `main` → `b7b02b9b`; revisão → `b7b02b9b` (o mesmo snapshot) | `viabilidade/resolucao_e_argumentos.txt` |
| O vLLM 0.33 aceita as duas linhas de comando | a única diferença é `revision`; modelo, nome servido e fração iguais | idem |
| O cache da produção não muda | 0 arquivos alterados no `modelos/hub` | idem |
| Execuções reais do `pegasus-llm` desde 01/12 | 12 subidas, de 41 a 70 s (mediana 43 s); 14 paradas, mediana 1 s e máximo 90 s; API: 58 subidas, de 1 a 4 s. 11 registros de falha, todos em dias de mudança de configuração (16/12: memória do cache KV ao ligar a visão) | `viabilidade/subidas_anteriores.txt`, `subidas_resumo.txt` |
| A execução atual da produção | 0 linhas de erro no `pegasus-llm` e na `pegasus-api` | relatório desta revisão |
