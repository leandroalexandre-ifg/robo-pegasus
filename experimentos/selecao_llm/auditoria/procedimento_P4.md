# Procedimento operacional definitivo: manutenção da P4 (fixação da revisão do 9B)

**Autoria:** Leandro Alexandre Freitas.
**Data:** 2026-12-21. Substitui, como procedimento a executar, a §3.3 do [`checkpoint_B.md`](checkpoint_B.md), que fica como histórico.
**Situação:** pronto. **Só com autorização operacional expressa**, na data e no horário confirmados pelo coordenador.

## 1. O que muda

Muda só o perfil `servidor/llm/qwen3.5-9b.env`. O `--revision b7b02b9b0e128b5961be3226ce85d71cd52a94a7` entra no `PEGASUS_LLM_ARGS`, e o comentário da revisão é atualizado. O `PEGASUS_MODELO`, as unidades, a API, a porta e o nome servido (usado pelo painel) não mudam.

| Branch | Commit | Conteúdo |
| --- | --- | --- |
| `manutencao/p4-revisao-9b` | `23feeb4` | a mudança, sobre a `main` `05558ce` (4 linhas a mais e 2 a menos num único arquivo) |
| `manutencao/p4-reversao` | `5b190bc` | o revert, empilhado: o perfil volta a ser idêntico ao de `05558ce` (conferido) |

**Hoje a mudança não troca nenhum arquivo carregado.** O `refs/main` aponta para `b7b02b9b`, e as duas configurações, com `main` e com a revisão, resolvem para o mesmo snapshot (evidência §6). O efeito da P4 é impedir que uma mudança futura do `refs/main` altere o modelo sem registro.

## 2. Papéis

| Papel | Pessoa |
| --- | --- |
| Coordenador (autoriza, decide o rollback manual) | o coordenador do projeto |
| Operador (executa os comandos) | Leandro Alexandre Freitas |
| **Responsável pela exclusividade da GPU (AU4)** | **a designar formalmente pelo coordenador** (proposta: §7 de [`verificacoes_pre_P4.md`](verificacoes_pre_P4.md)) |
| Responsável pelo painel orçamentário (pedido de verificação depois) | quem desenvolve o painel, que usa o mesmo vLLM |

## 3. Aviso prévio (AU5)

1. **Pelo menos 24 h antes,** o operador envia o aviso aos responsáveis pelos tablets do piloto e ao responsável pelo painel. O aviso informa a data, o horário, a duração prevista (até 10 min sem LLM; o robô fica "desconectado" e o painel sem respostas) e o contato. O texto-modelo está na §7 de `verificacoes_pre_P4.md`.
2. **30 min antes:** lembrete aos mesmos destinatários.
3. **No fim:** aviso de conclusão (ou de rollback), com o horário de volta.
4. Quem recebeu e quando fica no relatório da manutenção. Sem confirmação do responsável pelo painel, a manutenção não começa.

## 4. Passos

Variáveis (sem segredos): `EXP=/data/projects/leandro/robo-pegasus-experimentos`, `PROD=/data/projects/leandro/robo-pegasus`, `M=$EXP/ensaios/P4/manutencao`, `PY=$EXP/venvs/base/bin/python`. Os comandos de validação rodam em `cd $EXP/repo/experimentos/selecao_llm` com `PYTHONPATH=$EXP/repo/servidor`.

**Registro de tempos** (a fonte da indisponibilidade medida no orçamento): `marca() { echo "$(date -u +%FT%TZ) $1" >> $M/tempos_p4.txt; }`.

| # | Onde | Ação | Critério para seguir |
| --- | --- | --- | --- |
| 0 | servidor | `mkdir -p $M; marca inicio`; `scripts/estado_servidor.sh > $M/retrato_antes.txt` | — |
| 1 | servidor | Responsável pela exclusividade: `$PY -m scripts.exclusividade --modo inicio` | **LIVRE** (senão a manutenção é adiada) |
| 2 | servidor | `curl -s 127.0.0.1:8100/status`: `sessoes.total` | **0** tablets (senão, esperar ou adiar) |
| 3 | servidor | Linha de base com a produção no ar: `$PY -m scripts.validar_p4 antes --saida $M`; `marca linha_de_base` | `ok: true` (integridade, configuração sem revisão, `/v1/models`, `/status`, 3 pedidos e turno de teste) |
| 4 | Mac | `git fetch && git push origin manutencao/p4-revisao-9b:main` (fast-forward; recusa se a `main` não estiver em `05558ce`); `marca merge` | push aceito |
| 5 | servidor | `cd $PROD && git pull --ff-only && git rev-parse --short HEAD && git status --porcelain` | HEAD `23feeb4`, sem alterações locais |
| 6 | servidor | `marca producao_parada`; `systemctl --user stop pegasus-api pegasus-llm`; `systemctl --user is-active pegasus-api pegasus-llm` | as duas `inactive`; `nvidia-smi` sem processos do Pegasus |
| 7 | servidor | `$PY -m scripts.exclusividade --modo inicio` | **LIVRE** (senão: conflito; §5, item 4) |
| 8 | servidor | `systemctl --user reset-failed pegasus-llm pegasus-api; pegasus-ligar`; acompanhar `pegasus-status` | `/status` com `llm.disponivel` em até 10 min; então `marca producao_restaurada` |
| 9 | servidor | `$PY -m scripts.validar_p4 depois --saida $M`; `marca validacao` | **critérios de sucesso (§5)** |
| 10 | — | Responsável pelo painel: um pedido do painel | resposta normal |
| 11 | servidor | `marca fim`; `scripts/estado_servidor.sh > $M/retrato_depois.txt`; `$PY -m scripts.conferir_ciclo orcamento --manutencao $M/tempos_p4.txt > $M/orcamento.json` | orçamento recalculado com o tempo medido |
| 12 | Mac | Evidências para `auditoria/evidencias_ensaios/P4/manutencao/`, `SHA256SUMS`, relatório ao auditor | aprovação formal da P4 (condição 5) |

## 5. Critérios de sucesso e de rollback

**A P4 está aprovada (condição 4: evidência operacional, não simulada)** se **todos** valem depois do passo 9:

1. `validar_p4 depois` com `ok: true`, o que inclui:
   - integridade dos 14 arquivos do snapshot pelo manifesto versionado;
   - perfil com o `PEGASUS_MODELO` de sempre e `--revision b7b02b9b…`, sem `--tokenizer-revision`, com o `llm.env` apontando para ele;
   - linha do engine **da execução atual** com `revision=` e `tokenizer_revision=` iguais ao commit;
   - `revisao_do_modelo` com `comprovada: true` e `fonte: args_revision`;
   - `/v1/models` com o id `RedHatAI/Qwen3.5-9B-FP8-dynamic`;
   - `/status` com `llm.disponivel`;
   - pedidos de texto, ferramenta (chamada extraída pelo parser) e imagem sintética corretos;
   - turno de teste do R7 registrado;
   - memória na 5090 a ±5% da linha de base;
2. `NRestarts=0` no `pegasus-llm` e no `pegasus-api` depois da subida, e nenhuma linha `ERROR` no log da execução atual do `pegasus-llm`;
3. pedido do painel respondido;
4. indisponibilidade medida (`producao_parada` → `producao_restaurada`) de até 10 min.

As respostas a temperatura 0 iguais às da linha de base são **informativas**. Os arquivos são os mesmos, mas o vLLM não garante igualdade bit a bit entre subidas. Uma diferença vai ao relatório e não reprova sozinha.

**Rollback** (decisão do operador, comunicada na hora ao coordenador) quando **qualquer** critério de 1 a 4 falhar:

1. `marca rollback_inicio`; no Mac: `git push origin manutencao/p4-reversao:main` (fast-forward);
2. no servidor: `git pull --ff-only` (HEAD `5b190bc`; `sha256sum servidor/llm/qwen3.5-9b.env` igual ao do R0 da linha de base, `validacao_antes.json`);
3. passos 6, 7 e 8 de novo;
4. `$PY -m scripts.validar_p4 antes --saida $M/rollback`. Esse comando confere a configuração anterior: perfil sem revisão, engine com `main`, mesmo id, `/status`, pedidos, turno de teste e memória.

**Rollback bem-sucedido** quando esse último comando dá `ok: true`, com `NRestarts=0` e o painel respondendo. Nesse caso, a P4 fica reprovada, a causa vai ao relatório e o ciclo A não é solicitado.

**Se a subida falhar** (no passo 8 ou no rollback), por exemplo por falta de memória para o cache KV, como aconteceu seis vezes em 16/12 ao ligar a visão:
- `nvidia-smi` mostra outro processo na 5090: é **conflito**. A produção fica desligada e o coordenador é avisado. Nada é feito sobre o processo alheio.
- 5090 livre: `reset-failed` e uma nova tentativa com o perfil anterior (rollback). Se ainda falhar, a produção fica desligada, coordenador e usuários são avisados, e nada mais é tentado sem nova decisão.

## 6. Viabilidade da recuperação (demonstrada sem reiniciar a produção)

| Evidência | Resultado | Arquivo |
| --- | --- | --- |
| Reversão pronta | o commit `5b190bc` deixa o perfil idêntico ao da `main` `05558ce` | `git diff main manutencao/p4-reversao` vazio no perfil |
| As duas configurações resolvem offline (CPU, `HF_HUB_OFFLINE=1`, `local_files_only`) | `main` → `b7b02b9b`; revisão → `b7b02b9b` (o mesmo snapshot) | `viabilidade/resolucao_e_argumentos.txt` |
| O vLLM 0.33 aceita as duas linhas de comando | a única diferença é `revision`; modelo, nome servido e fração iguais | idem |
| O cache da produção não muda | 0 arquivos alterados no `modelos/hub` depois da resolução | idem |
| Subidas reais do `pegasus-llm` desde 01/12 (journal) | 12 subidas: `Started` → `Application startup complete` em 41 a 70 s (mediana 43 s); 14 paradas: mediana 1 s, máximo 90 s; API: 58 subidas, de 1 a 4 s. 11 registros de falha, todos em dias de mudança de configuração (2/12: 2; 9/12: 1; 16/12: 8, memória do cache KV ao ligar a visão) | `viabilidade/subidas_anteriores.txt`, `subidas_resumo.txt` |
| Validação passiva de hoje | integridade, perfil, `/v1/models` e `/status` ok | `linha_de_base/2_validacao_antes_sem_pedidos.json` |

Pelos tempos medidos, parar, subir e validar cabe em cerca de 3 a 5 min, e o rollback completo em mais 3 a 5 min. No pior caso, a manutenção com rollback fica dentro dos 10 min reservados no orçamento.
