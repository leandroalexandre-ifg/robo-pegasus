# Seleção do LLM do Pegasus

Avaliação experimental dos modelos de linguagem candidatos para o robô, com pontos de controle e auditoria externa.

**Estado: preparação da 1ª janela concluída (2026-12-21), depois das deliberações do coordenador sobre o ponto B (AU4, AU5, AU10 e AU11 condicionadas; P4 opção a; AU6 pendente): `experimento.env` gerado, roteiros dos ciclos A e B e da janela principal, conferência objetiva dos ciclos e orçamento de 4 h 30 min, validação da P4 (linha de base passiva aprovada) e plano revisado ([`auditoria/preparacao_janela_1.md`](auditoria/preparacao_janela_1.md), [`auditoria/plano_janela_1.md`](auditoria/plano_janela_1.md)). Aguarda autorização expressa para a manutenção da P4 e para a noite dos ciclos A e B; a janela principal, E3 e E4 dependem de nova autorização.** Pendências humanas: revisão e imagens da F1 e selo da bateria V. O SciTech Ear está fora do escopo: sobre ele, só `systemctl is-active` e `nvidia-smi`. Nenhum modelo foi baixado e a produção não foi alterada.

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
