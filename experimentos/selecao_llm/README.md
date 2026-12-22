# Seleção do LLM do Pegasus

Avaliação experimental dos modelos de linguagem candidatos para o robô, com pontos de controle e auditoria externa.

**Estado: P4 aprovada (21/12/2026; [`auditoria/relatorio_P4b.md`](auditoria/relatorio_P4b.md)). Ciclo A: 1ª execução reprovada (10/12, preservada; [`auditoria/relatorio_cicloA.md`](auditoria/relatorio_cicloA.md)), corrigida em `ebb45e6` ([`auditoria/correcao_cicloA.md`](auditoria/correcao_cicloA.md)) e **2ª execução aprovada, 12/12** (21/12, 1,9 min sem a produção; [`auditoria/relatorio_cicloA2.md`](auditoria/relatorio_cicloA2.md)). **Ciclo B aprovado, 13/13** (21/12, guarda com 0,159 s de atraso, 20,9 min sem a produção; [`auditoria/relatorio_cicloB.md`](auditoria/relatorio_cicloB.md)). Orçamento: 28,4 min usados, saldo 241,6; `--duracao-min` proposta da principal: 164. Ciclo B aprovado pelo auditor. Consolidação ([`auditoria/consolidacao_checkpoint_B.md`](auditoria/consolidacao_checkpoint_B.md)), revisão humana da F1 ([`datasets/revisao_f1.md`](datasets/revisao_f1.md)) e roteiro definitivo da janela principal ([`auditoria/roteiro_janela_principal.md`](auditoria/roteiro_janela_principal.md), 164 min) entregues; parecer pré-operacional de 22/12/2026 incorporado: `--duracao-min 150` (guarda aos 165, pior caso estimado de 182), 18 casos sem visão, pacote dos avaliadores em [`datasets/pacote_avaliadores/`](datasets/pacote_avaliadores/00_LEIA_PRIMEIRO.md) e hashes congelados em `datasets/MANIFESTO_F1.sha256`. Janela principal não iniciada, aguardando as pendências humanas ([`auditoria/verificacao_pre_operacional.md`](auditoria/verificacao_pre_operacional.md)) e a autorização expressa.** Pendências humanas: revisão e imagens da F1 e selo da bateria V. O SciTech Ear está fora do escopo: sobre ele, só `systemctl is-active` e `nvidia-smi`. Nenhum modelo foi baixado e a produção não foi alterada.

| Entregável | Arquivo |
| --- | --- |
| Relatório do ponto de controle A2 | [auditoria/checkpoint_A2.md](auditoria/checkpoint_A2.md) |
| Revisão corretiva do A2 (4º parecer) | [auditoria/checkpoint_A2_revisao.md](auditoria/checkpoint_A2_revisao.md) |
| Ajustes do 5º parecer | [auditoria/checkpoint_A2_revisao2.md](auditoria/checkpoint_A2_revisao2.md) |
| Ensaios E0–E2: consolidado, rastreabilidade, pendências e recomendações | [auditoria/ensaios_E0_E2_consolidado.md](auditoria/ensaios_E0_E2_consolidado.md) |
| Encerramento da preparação: P1–P3, revalidação da E2, P4 e plano da 1ª janela | [auditoria/encerramento_preparacao.md](auditoria/encerramento_preparacao.md) |
| Resumo para o auditor (etapas 0–2) | [auditoria/checkpoint_A.md](auditoria/checkpoint_A.md) |
| Respostas aos pareceres do Checkpoint A (rastreabilidade) | [auditoria/resposta_parecer_A.md](auditoria/resposta_parecer_A.md) |
| Plano operacional por pontos de controle, recursos e autorizações | [auditoria/plano_operacional.md](auditoria/plano_operacional.md) |
| E0 — Auditoria do estado atual | [relatorios/E0_auditoria.md](relatorios/E0_auditoria.md) |
| E1 — Inventário técnico dos modelos | [relatorios/E1_inventario.md](relatorios/E1_inventario.md) |
| E2 — Protocolo experimental | [relatorios/E2_protocolo.md](relatorios/E2_protocolo.md) |

Estrutura (os testes rodam com `pytest` nesta pasta; os scripts usam `servidor/app`):

- `configuracoes/`: perfis de cada modelo, sem segredos.
- `datasets/`: baterias isoladas I1 a I6 e a rubrica.
- `scripts/`: execução, coleta e análise.
- `resultados_processados/`: tabelas, gráficos e o manifesto dos resultados brutos.
- `relatorios/`: E0 a E8.
- `auditoria/`: um relatório por checkpoint.

Os resultados brutos ficam fora do Git, no servidor, em `/data/projects/leandro/robo-pegasus-experimentos/`, com os hashes no manifesto. Pesos, gravações de voz e segredos nunca entram no repositório.
