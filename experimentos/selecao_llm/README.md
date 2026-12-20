# Seleção do LLM do Pegasus

Avaliação experimental dos modelos de linguagem candidatos para o robô, com pontos de controle e auditoria externa.

**Estado: Checkpoint A (planejamento) na revisão 4 (ponto de controle A1), depois do terceiro parecer do auditor (aprovação técnica condicionada); aguardando o parecer final e a autorização do coordenador.** O SciTech Ear está fora do escopo: sobre ele, só `systemctl is-active` e `nvidia-smi`. Nenhum modelo foi baixado, nada foi instalado e a produção não foi alterada.

| Entregável | Arquivo |
| --- | --- |
| Resumo para o auditor (etapas 0–2) | [auditoria/checkpoint_A.md](auditoria/checkpoint_A.md) |
| Respostas aos pareceres do Checkpoint A (rastreabilidade) | [auditoria/resposta_parecer_A.md](auditoria/resposta_parecer_A.md) |
| Plano operacional por pontos de controle, recursos e autorizações | [auditoria/plano_operacional.md](auditoria/plano_operacional.md) |
| E0 — Auditoria do estado atual | [relatorios/E0_auditoria.md](relatorios/E0_auditoria.md) |
| E1 — Inventário técnico dos modelos | [relatorios/E1_inventario.md](relatorios/E1_inventario.md) |
| E2 — Protocolo experimental | [relatorios/E2_protocolo.md](relatorios/E2_protocolo.md) |

Estrutura prevista (preenchida a partir do Checkpoint B):

- `configuracoes/`: perfis de cada modelo, sem segredos.
- `datasets/`: baterias isoladas I1 a I6 e a rubrica.
- `scripts/`: execução, coleta e análise.
- `resultados_processados/`: tabelas, gráficos e o manifesto dos resultados brutos.
- `relatorios/`: E0 a E8.
- `auditoria/`: um relatório por checkpoint.

Os resultados brutos ficam fora do Git, no servidor, em `/data/projects/leandro/robo-pegasus-experimentos/`, com os hashes no manifesto. Pesos, gravações de voz e segredos nunca entram no repositório.
