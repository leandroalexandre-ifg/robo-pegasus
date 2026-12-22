# Relatório do ciclo A do Checkpoint B: reprovado (restauração bem-sucedida)

**Autoria:** Leandro Alexandre Freitas.
**Data:** 21/12/2026, das 21h12 às 21h15 (Brasília); janela `20261222-001201-0a1451` (UTC).
**Autorização:** "Autorização do ciclo A" (referência `acbc850`) e a confirmação das condições administrativas pelo coordenador.
**Roteiro:** `scripts.roteiros:ciclo_a`, `--duracao-min 20` (guarda aos 35 min), clone em `acbc850`, sem alteração de código; comando da §3 do [`plano_janela_1.md`](plano_janela_1.md).
**Evidências:** [`evidencias_ensaios/cicloA/`](evidencias_ensaios/cicloA/) (`preparacao/`, `execucao/`, `pos/`), somas em `SHA256SUMS_cicloA`.

## 1. Resultado

**Ciclo A reprovado: 10 de 12 critérios** (veredito do `conferir_ciclo`, sem flexibilização). Os dois critérios falsos têm **uma única causa**, um defeito do script de recuperação (§4): o R7 verificou a produção 1 s depois de subir as unidades, antes de o vLLM terminar de carregar.

**A restauração da produção, porém, funcionou:** a produção voltou sozinha pelo `finally`, depois do SIGTERM, sem intervenção manual. A conferência independente feita depois da carga (§5) passou em tudo. Conforme o item 6 da autorização, os experimentos estão interrompidos; o ciclo B não foi e não será iniciado.

## 2. Os 12 critérios

| # | Critério | Resultado | Observado |
| --- | --- | --- | --- |
| C1 | `terminal_restaurada` | ✅ | `restaurada` |
| C2 | `r7_sucesso` | ❌ | `falha`: `unidades_ativas` True, `mesmo_r0` True, `so_pegasus_na_gpu` True; `llm_disponivel`, `mesmos_args` e `mesmo_modelo` **None** (vLLM carregando); `memoria_ate_5pct` **False** (vLLM ainda fora da GPU); `turno_de_teste` **False** (LLM indisponível) |
| C3 | `sem_impedimento` | ✅ | nenhum |
| C4 | `encerrada` | ✅ | True |
| C5 | `supervisao_encerrada` | ✅ | True; guarda e vigia paradas e descarregadas |
| C6 | `b1_saudavel_antes_da_interrupcao` | ✅ | `vllm_B1_iniciado`, `vllm_B1_saudavel`, `ciclo_a_pronto_para_interromper` |
| C7a | `caminho_do_sinal` | ✅ | `interrompida: sinal`, sem `encerrada_por` (foi o `finally`) |
| C9 | `sem_transitorias_carregadas` | ✅ | nenhuma `pegasus-exp-*`/`pegasus-sup-*` |
| C10 | `producao_ativa` | ✅ | as três unidades `active` |
| C11 | `r0_integro` | ✅ | `integridade_do_r0` vazia |
| C12 | `sem_alerta_novo` | ❌ | `ALERTA` gravado pelo R7 com a falha acima (consequência do C2) |
| C13 | `indisponibilidade_no_limite` | ✅ | 1,7 min (R2 → terminal), limite 25 min |

## 3. Linha do tempo e tempos

| UTC | Evento |
| --- | --- |
| 00:12:01 | início; guarda armada (2100 s) e vigia; R2: produção desligada (`stop` das três unidades) |
| 00:12:02 | B1 (`pegasus-exp-vllm`, 0,80 da GPU, `--revision b7b02b9b…`, porta 8111) iniciada |
| 00:13:33 | B1 saudável (`/health`) e marco de pronto: **inicialização da B1 em 91 s**; na 5090 só a B1 (25.986 MiB) |
| 00:13:42 | SIGTERM (`systemctl --user kill --kill-whom=main --signal=SIGTERM pegasus-sup-janela`) |
| 00:13:42–43 | R5: B1 parada e ausência confirmada; R6: busca, llm e api iniciadas e `active`; integridade do R0 conferida |
| 00:13:43 | **R7 executado imediatamente** → falha; `ALERTA`; supervisão encerrada; terminal `restaurada` |
| 00:14:32 | vLLM da produção pronto (`Application startup complete`): **recuperação em 50 s** depois do start |
| 00:14:37 | `/health` 200; API com `llm.disponivel` true |

- **Indisponibilidade:** 1,7 min pela métrica do plano (R2 → terminal); **2,6 min de fato** sem LLM (00:12:01 → 00:14:37), porque o terminal foi gravado antes da carga. O relatório registra os dois; o orçamento abaixo usa a métrica do plano, e a diferença (0,9 min) não muda nenhuma conclusão.
- **Do SIGTERM à produção funcional:** 55 s.

## 4. Causa da falha

Em `scripts/janela.py`, o R6 (`restaurar`) espera só o `systemctl is-active` das unidades, e o R7 (`verificacao_funcional`) começa logo depois. O systemd dá o `pegasus-llm` como `active` assim que o processo nasce, mas o vLLM leva ~50 s para carregar o modelo; o R7 não espera o `/health` nem o `llm.disponivel` da API. O simulador dos testes (`testes/test_janela.py`) deixa o LLM disponível no mesmo instante em que a unidade fica ativa, por isso o defeito não apareceu. Na P4 o executor (`manutencao_p4`) já esperava o `/health` antes de validar, e passou.

**Correção proposta (não aplicada, aguarda o parecer):** no R7, antes das checagens, esperar até um limite (por exemplo 180 s, dentro do prazo da recuperação) o `/health` do vLLM da produção e o `llm.disponivel` da API, com a exclusividade conferida a cada volta; ao estourar o limite, seguir com as checagens (que então falham de verdade). Mais um teste de regressão no simulador com carga demorada do LLM (o R7 tem de esperar e passar; com o LLM que nunca fica pronto, tem de falhar no limite). A tabela de critérios não muda.

## 5. Integridade da produção restaurada (conferência independente, 21h14)

Depois da carga, com o mesmo conjunto de checagens do R7 feito à mão (`pos/producao_pos_ciclo.txt`):

- `pegasus-llm` (MainPID 3008995), `pegasus-api` (3009028) e `pegasus-busca` (3008948) `active`, `NRestarts=0`;
- `/status`: `llm.disponivel` true, 0 sessões; `/v1/models`: `RedHatAI/Qwen3.5-9B-FP8-dynamic`;
- engine da nova execução com `revision=tokenizer_revision=b7b02b9b0e128b5961be3226ce85d71cd52a94a7`;
- checkout `fc3c4bf`, limpo; integridade do R0 vazia (perfil, `pegasus.env`, unidades e `vllm_serve.py` pelos sha256);
- 5090: só a API (2.400 MiB) e o vLLM (14.718 MiB), 17.118 MiB contra 17.478 do R0 (−2,1%, dentro de ±5%);
- nenhuma unidade experimental carregada;
- **turno de teste pela API: sucesso** (sessão `7ed39ee4`, `pos/turno_r7_manual.txt`);
- nenhuma linha de erro no journal da API desde a restauração.

## 6. Exclusividade e SciTech Ear

- Preparação: `exclusividade --modo inicio` **LIVRE** (unidades do SciTech `inactive` pela verificação passiva autorizada; na 5090 só o Pegasus).
- Durante a janela, o script conferiu a exclusividade (modo `restauracao`) a cada etapa (antes de subir a B1, na espera do `/health`, antes e depois da subida da produção e no R7); nenhum conflito: sem impedimento, sem `desligada_por_conflito`, e `so_pegasus_na_gpu` True no R7. Com a B1 no ar, a 5090 tinha só ela.
- Do SciTech Ear, só `systemctl is-active` e `nvidia-smi`. Nada foi alterado, reiniciado ou consultado.

## 7. Orçamento atualizado

`conferir_ciclo orcamento` com a P4 (as duas tentativas) e o ciclo A (`pos/orcamento.json`): **4,7 min usados, saldo de 265,3 min**; ciclos A e B cabem com a reserva de 45 min; `--duracao-min` da principal: 188. Com os 2,6 min reais do ciclo A, o saldo seria 264,4 min.

## 8. Falhas e riscos residuais

- **Falha:** o R7 do script não espera a carga do LLM; enquanto não for corrigido, todo ciclo (A, B ou principal) terminará com R7 em `falha` e `ALERTA`, mesmo com a restauração correta. Isso também afeta a guarda do ciclo B, que usa a mesma recuperação.
- **`ALERTA` pendente:** o arquivo `$EXP/ALERTA` continua no servidor, como manda o plano (§6), até o parecer; a cópia está em `execucao/ALERTA`.
- **Métrica C13:** mede até o terminal, gravado antes da carga; subestima a indisponibilidade real em ~50 s. Proposta: gravar o terminal (ou um marco `producao_funcional`) só depois do R7 com a espera acima, para o C13 medir até a produção funcional.
- A restauração em si (R5, R6, integridade, encerramento da supervisão) se comportou como previsto, e a produção está íntegra.

## 9. Recomendação

1. Não iniciar o ciclo B (o código também o recusa: o veredito do A não tem os 12 critérios).
2. Submeter ao auditor a correção do §4 (espera da prontidão no R7 e marco de produção funcional), com testes de regressão.
3. Depois de aprovada e testada, repetir o ciclo A numa nova autorização (pior caso de 25 min; o saldo comporta).
