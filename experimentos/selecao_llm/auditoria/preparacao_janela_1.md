# Relatório consolidado: preparação da 1ª janela (antes da P4 e dos ciclos A e B)

**Autoria:** Leandro Alexandre Freitas.
**Data:** 2026-12-21. **Branch:** `experimentos/selecao-llm`, commits `9416599` e `2360511` (e o deste relatório).
**Situação:** preparação concluída. **Nenhuma intervenção operacional foi feita, e nenhuma será feita sem autorização expressa.**

Atende às deliberações do coordenador sobre o ponto B (AU4, AU5, AU10 e AU11 condicionadas; P4 pela opção a; AU6 pendente) e às ações 1 a 10 pedidas. O plano operacional revisado é o [`plano_janela_1.md`](plano_janela_1.md) (revisão 2).

## 1. O que foi feito, por ação

| # | Ação pedida | Resultado | Onde |
| --- | --- | --- | --- |
| 1 | `experimento.env`, os três roteiros e as pendências da 1ª janela | `experimento_env.py` gerou `~/.config/robo-pegasus/experimento.env` no servidor (modo 600, 49 linhas, sha256 `cb7e6ea1…`). Ele reproduz a configuração funcional da execução atual da API (conferido: igual fora os tokens), isola tudo em `$EXP` e traz tokens novos. Roteiros `ciclo_a`, `ciclo_b` e `principal` em `roteiros.py`. Também prontos: as falas sintéticas do R7 e da instrumentação (Piper na CPU, 10 WAVs com sha256) e o `turno_r7.sh` | plano §2 e §3; `evidencias_ensaios/preparacao_j1/` |
| 2 | Guarda que passa dos 15 min de folga durante a recuperação normal | Ela registra o disparo, espera a trava da restauração e não age de novo; só para o timer e a vigia, e o R8 do script encerra a janela. Teste novo | plano §6.2; `test_b_guarda_durante_a_recuperacao_normal_espera_e_nao_age` |
| 3 | Procedimento manual para unidades que sobram no R5 | Inspecionar, parar pelo nome exato e identificar processos pelo `/proc/PID/cgroup` (nunca o `environ`). Processo sem identificação não é encerrado: é conflito e vai ao coordenador | plano §6.1 |
| 4 | Critérios objetivos dos ciclos A e B | 11 critérios por ciclo (errata: 11 linhas na tabela, mas 12 condições no ciclo A e 13 no B; ver `verificacoes_pre_P4.md`, §5), conferidos pelo `conferir_ciclo`. Cada critério sai com o valor observado, e qualquer falso reprova o ciclo | plano §4; `conferir_ciclo.py`, `test_conferir_ciclo.py` |
| 5 | Critérios de sucesso do rollback e procedimento alternativo | Definição de rollback bem-sucedido. Sequência automática, depois `restaurar --coordenador`, depois `pegasus-ligar` manual com exclusividade e R7 por fora. Sem sucesso, a produção fica desligada e o coordenador é avisado | plano §6 |
| 6 | Validação da P4 | `validar_p4.py`, nas fases `antes` e `depois`, confere: integridade pelo manifesto versionado; perfil com o nome da API e `--revision`; revisão na linha do engine e `revisao_do_modelo`; `/v1/models` e `/status`; pedidos de texto, ferramenta e imagem sintética a temperatura 0; turno de teste; memória a ±5%. **Linha de base passiva tirada hoje: aprovada** | `checkpoint_B.md` §3.3; `evidencias_ensaios/P4/linha_de_base/` |
| 7 | Indisponibilidade acumulada dentro de 4 h 30 min | O `conferir_ciclo orcamento` mede a indisponibilidade de cada janela do script (do R2 ao terminal) e soma a P4 por precaução. A duração da principal sai do saldo medido, de modo que a pior saída dela ainda preserve os 45 min de reserva | plano §5 |
| 8 | Os 3 casos de visão (AU8) sem prejudicar a comparabilidade | O mesmo subconjunto de 18 casos para todas as configurações, com hash. A visão fica "não avaliada" (nem acerto, nem erro). Os 3 casos rodam depois, para todas as configurações, com as mesmas imagens | plano §8 |
| 9 | Documentação, testes e evidências | Suíte no servidor: **293 testes passando**, ruff limpo. Os testes novos cobrem roteiros, conferência, P4, instrumentação, cache e regressão do R0. `SHA256SUMS_preparacao_j1` | `evidencias_ensaios/` |
| 10 | Rastreabilidade | Commits com autoria de Leandro Alexandre Freitas; nada na `main` | `git log` |

## 2. Achado da preparação (corrigido)

A linha de base passiva da P4 não encontrou a linha do engine no log do `pegasus-llm`. A causa: o aquecimento do cache escreve no log a cada 60 s, e a linha da subida em uso (16/12) está cerca de 200 mil linhas para trás. **O mesmo defeito estava no R0:** o `args_do_vllm` lia só as últimas 2000 linhas. Na produção atual, o R0 sairia sem `args_vllm`, e o ciclo A abortaria antes do R2.

Correção (`2360511`): a leitura passou a ser pela execução atual da unidade, com o `InvocationID` e o `journalctl _SYSTEMD_INVOCATION_ID=… -g`, que leva 1,3 s no servidor. Isso vale para o R0, para a validação da P4 e para o `experimento_env`. A segunda linha de base foi aprovada. A primeira, que reprovou, fica nas evidências. Um teste de regressão foi acrescentado.

A primeira linha de base também acusou o `.gitattributes`, que o manifesto sha256 da P4 não cobre porque o glob não pegava arquivos ocultos. Esse arquivo já estava conferido pelo blob (`conferencia_blobs.txt`) e não é lido pelo vLLM. Ele vai ao resultado com o hash, sem reprovar.

## 3. Produção e restrições

- Antes e depois: mesmos MainPIDs (2828499, 2934072, 2816844), `NRestarts=0` e a mesma memória na 5090 (15196 e 2402 MiB).
- **Leituras feitas na produção:**
  - `journalctl` das unidades do Pegasus;
  - GETs em `/v1/models` e `/status`;
  - `systemctl show` e `nvidia-smi`;
  - sha256 do snapshot, com `nice` e `ionice`.
- **Nada disso aconteceu:**
  - nenhum pedido de inferência;
  - nenhum reinício;
  - nenhuma carga na GPU (as falas foram sintetizadas na CPU, com `CUDA_VISIBLE_DEVICES` vazio);
  - nenhum download;
  - nenhuma leitura do conteúdo do `pegasus.env`;
  - nenhum contato com o SciTech Ear;
  - E3 e E4 não iniciados.

## 4. Riscos residuais

| # | Risco | Efeito | Tratamento |
| --- | --- | --- | --- |
| R-1 | Variáveis do `pegasus.env` que não aparecem no resumo do log ficam no padrão do código no `experimento.env` | diferença funcional não detectada entre a API experimental e a produção | proposta: comparação **só dos nomes** das variáveis do `pegasus.env`, sem valores, se o coordenador autorizar |
| R-2 | O `turno_r7.sh` carrega o `pegasus.env` no processo do cliente, como no uso documentado do `scripts.cliente_ws`, para obter o token do tablet `bateria` | segredo em memória de um processo de curta duração; nada é impresso nem copiado | pedir a ciência do auditor; a alternativa seria um token de teste próprio, o que exigiria mudar a produção |
| R-3 | `previa_cancelada` não é reproduzível ao vivo com o cliente atual | um evento da E2, §7.1, sem validação real | coberto pelos testes do A2; marcado "não validado ao vivo" no resultado |
| R-4 | Sem gravações do dublê; o SearXNG fica parado na janela | o clima e a Wikipédia dependem da internet; a busca falha por desenho (é o cenário de falha) | registrado por cenário; afeta só a janela principal |
| R-5 | Roteiros validados só no simulador | o primeiro uso real é o próprio ciclo A | o ciclo A é o primeiro teste da noite e é desenhado para recuperar mesmo com falha do roteiro |
| R-6 | Recuperação acima da folga da guarda testada só no simulador | — | comportamento definido e testado (§6.2 do plano); o tempo real de cada etapa é medido nos ciclos |
| R-7 | Fração 0,80 da B1 é estimativa | a B1 pode não caber se houver memória ocupada | a exclusividade exige a 5090 livre; falha de carga é R3 (recuperação normal) |
| R-8 | Tolerância de 2 s no disparo da guarda | reprovação do ciclo B por atraso do systemd | critério mantido; atraso registrado; sem repetição automática |
| R-9 | AU7 (revisão da F1) e AU8 (imagens) pendentes | só a janela principal | §8 do plano |
| R-10 | Responsável pela exclusividade (AU4) e data e aviso (AU5) ainda não definidos | condições das autorizações | **bloqueiam** a manutenção e a noite 1 até serem cumpridas |

## 5. Cronograma proposto (datas a confirmar pelo coordenador, condição da AU5)

| Etapa | Proposta | Indisponibilidade | Depende de |
| --- | --- | --- | --- |
| Manutenção da P4 | um dia útil à noite, no mínimo 1 dia antes da noite 1 (ex.: 22/12, 22h). Evitar a madrugada de terça (02:30, coleta semanal da transparência) | ~5 min (até 10 com rollback) | autorização expressa da manutenção; aviso ao painel |
| Noite 1: ciclos A e B | ≥ 1 dia depois da P4 aprovada (ex.: 23/12, 22h às 0h) | ~43 min previstos (A ~15, B ~28); pior caso aceito de 60 | AU4 e AU5 cumpridas; autorização expressa da intervenção; `validar_p4 depois` aprovado |
| Relatório da noite 1 ao auditor | dia seguinte | — | — |
| Janela principal | só com nova autorização expressa (AU11), depois de A e B aprovados e da AU7 | saldo do `orcamento` (duração prevista de ~145 min e pior caso dentro do limite com a reserva de 45 min) | AU11; AU7; AU8 opcional |

Acumulado previsto: 5 + 43 + ~160 (principal: 145 de duração, mais o R2 e a recuperação) ≈ 208 min; com a reserva de 45, 253 min. Pelo pior caso aceito, a P4 e os ciclos somam 70 min, a principal recebe 123 min de duração e o total, com a reserva, fecha em 270 min.

## 6. Pedido

Peço a autorização expressa, em separado, para:

1. **a manutenção da P4** (`checkpoint_B.md`, §3.3), na data que o coordenador definir;
2. **a noite 1 (ciclos A e B)**, depois da P4 aprovada e das condições da AU4 (responsável pela exclusividade) e da AU5 (data e aviso prévio).

Peço também a ciência do auditor sobre o R-2 e a decisão sobre a proposta do R-1.
