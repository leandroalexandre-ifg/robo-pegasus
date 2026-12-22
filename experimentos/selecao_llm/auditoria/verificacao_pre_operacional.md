# Verificação pré-operacional da janela principal

**Autoria:** Leandro Alexandre Freitas.
**Data:** 21/12/2026.
**Uso:** a lista é preenchida e assinada **antes** de pedir a autorização operacional, e repetida no bloco 0 da janela, no mesmo dia.
**Regra:** com qualquer item marcado ✗ ou vazio, a janela não começa.
**Base:**
- [`roteiro_janela_principal.md`](roteiro_janela_principal.md);
- [`plano_janela_1.md`](plano_janela_1.md);
- [`../datasets/revisao_f1.md`](../datasets/revisao_f1.md).

## A. Pendências humanas (antes do pedido de autorização)

| # | Verificação | Como se confere | Responsável | Situação hoje |
| --- | --- | --- | --- | --- |
| A1 | **Avaliadores identificados:** R1 e R2 avaliam tudo, e R3 desempata e calibra | nomes registrados em `auditoria/revisao_F1.md` | coordenador (AU7) | ✗ pendente |
| A2 | **Revisão humana da F1 concluída (etapa 1)** | formulários originais de R1 e R2 (e de R3, se houver desempate) em `auditoria/evidencias_revisao_f1/`, com o sha256 registrado no recebimento; tabela de decisão e concordância em `auditoria/revisao_F1.md`; declarações sem LLM e de independência assinadas | R1, R2, R3 e coordenador | ✗ pendente |
| A3 | **Decisão sobre os 3 casos de visão:** (a) as 3 imagens, com os requisitos do roteiro (§3), os gabaritos revisados na etapa 1 e o sha256; **ou** (b) aplicar a §8 do plano (18 casos para todas as configurações e visão numa sessão posterior) | decisão escrita do coordenador (AU8) | coordenador | ✗ pendente |
| A4 | **Hash definitivo da bateria.** Hoje: `f1.toml` com sha256 `ef353ea8…c972e`; 21 casos `118c6cfd…`; subconjunto de 18 casos `4276f24a…03b8`. Se a etapa 1 mudar algum caso, valem os novos hashes, gravados num commit **antes** da janela | `sha256sum datasets/f1.toml` e `hash_dos_casos` no clone do servidor, iguais aos registrados; o `f1_casos.json` da janela tem de bater com o subconjunto | operador | ✗ depende de A2 e A3 |
| A5 | **Guia e formulário congelados** (`revisao_f1.md` e `revisao_f1_formulario.toml`), com o sha256 registrado antes da janela. Nada muda depois de observar resultados | commit e sha256 no relatório | operador | ✓ (`aa45e90` e o commit desta lista; congelar no pedido) |
| A6 | **Responsável pela exclusividade da GPU** identificado formalmente (AU4, P-1a) | nome e contato no pedido de autorização | coordenador | ✗ pendente |
| A7 | **Comunicação prévia aos usuários** do Pegasus: data, horário e até **D + 32 min** sem o robô (182 min com D = 150; 196 com D = 164) | registro do aviso: data, meio e destinatários | coordenador (AU5) | ✗ pendente |
| A8 | **Painel orçamentário:** responsável avisado; confirmação de que o painel (que usa o vLLM do Pegasus) não será usado durante a janela; e quem confirma o painel **depois** da restauração | confirmação escrita do responsável | coordenador | ✗ pendente |
| A9 | **Duração da janela decidida** (`--duracao-min`): 164 (planejado, margem de 0,6 min) ou a redução proposta (150 recomendado, margem de 14,6 min; roteiro, §9.3) | decisão do auditor e do coordenador | auditor e coordenador | ✗ pendente |
| A10 | **Autorização operacional expressa** da janela principal (AU11), com a data e a duração | mensagem do coordenador | coordenador | ✗ pendente |

## B. Verificações técnicas no dia (bloco 0, só leitura; registro em `ensaios/principal/preparacao/`)

| # | Verificação | Critério |
| --- | --- | --- |
| B1 | Orçamento recalculado: `conferir_ciclo orcamento --janelas <A2> <B> --tempos <P4> <P4b> <A1>` | usado = 28,4 min e saldo = 241,6 min (ou o valor medido, se houver intervenção nova); `D + 32 + 45 + margem ≤ saldo` |
| B2 | Exclusividade: `exclusividade --modo inicio` | LIVRE; SciTech `inactive`; na 5090 só o Pegasus |
| B3 | Produção: `validar_p4 antes --sem-pedidos --revisao-esperada b7b02b9b0e128b5961be3226ce85d71cd52a94a7` | `ok: true`, revisão comprovada |
| B4 | Turno de teste com a produção no ar (`turno_r7.sh`) | sucesso, com a sessão registrada |
| B5 | Uso: `/status` e `/metrics` do vLLM; journal dos últimos 5 min | 0 sessões; nenhum pedido em curso; só o aquecimento (12 POSTs/min) |
| B6 | Estado da janela anterior: `pendencia_anterior` | nenhuma; sem `$EXP/ALERTA`; nenhuma `pegasus-exp-*` ou `pegasus-sup-*` carregada |
| B7 | Clone experimental | commit esperado e limpo; `experimento.env` com sha256 `cb7e6ea1…` e modo 600 |
| B8 | Hash da bateria no clone | igual ao A4 |
| B9 | Vereditos dos ciclos A e B (o `roteiros:principal` exige) | `veredito_aprovado` de A e de B não nulos |
| B10 | Retrato do servidor (`estado_servidor.sh`) | gravado |

## C. Critérios de interrupção e recuperação (revisados com o coordenador antes do início)

| # | Item | Referência |
| --- | --- | --- |
| C1 | **Interromper** (SIGTERM só ao processo principal; o `finally` faz R5 a R8) em: exclusividade CONFLITO ou INCONCLUSIVO; sinal do SciTech Ear; hash do R0 alterado; R2, R5 ou R8 sem confirmação; OOM do Whisper experimental; estado do systemd não previsto; indisponibilidade projetada acima do saldo | roteiro, §6; plano, §7 |
| C2 | **Nunca** `systemctl stop pegasus-sup-janela` (manda o sinal ao cgroup inteiro); nunca recuperação paralela; nunca ação sobre o SciTech Ear | plano, §3 e §6 |
| C3 | **Recuperação automática:** `finally` (R7 com prontidão de até 180 s; `restaurada` só com o R7 em sucesso), ou a guarda aos **D + 15 min** | roteiro, §7; validada nos ciclos A e B |
| C4 | **Sem restauração validada** (`restauracao_nao_validada`, `nao_restaurada`, `desligada_por_conflito`, `desligamento_nao_confirmado`): aviso imediato ao coordenador; `restaurar --coordenador` com a causa entendida e LIVRE, ou o procedimento manual do plano (§6, itens 3 e 4), **dentro da reserva de 45 min** | plano, §6 |
| C5 | **Recuperação acima de 15 min** depois do fim dos passos: aviso ao coordenador e o mesmo C4 | roteiro, §9.3 |
| C6 | Depois da janela: integridade da produção (revisão no engine, R0, VRAM, journal), exclusividade, painel confirmado pelo responsável, orçamento atualizado, `SHA256SUMS_principal` e relatório ao auditor. Nenhum E3 ou E4 sem nova autorização | roteiro, §8 |

**Assinaturas** (no dia):

| Papel | Nome | Data e hora |
| --- | --- | --- |
| Coordenador | | |
| Operador | | |
| Responsável pela exclusividade | | |
