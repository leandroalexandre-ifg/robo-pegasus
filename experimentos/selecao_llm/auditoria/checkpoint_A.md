# Checkpoint A — Relatório para auditoria (etapas 0, 1 e 2)

- **Revisão 2** (2026-12-20): depois do parecer do auditor sobre o commit `fb05fd07ef195bd154aea607e159d31ef83bc88c`. A rastreabilidade de cada determinação está em [resposta_parecer_A.md](resposta_parecer_A.md).
- **Estado:** **aprovação definitiva pendente.** O E3 não foi iniciado.
- **Branch:** `experimentos/selecao-llm`.
- **Commit de referência do Pegasus:** `05558ce2d4eb883974521f5fb68479bf439a87c7`.
- **Entregáveis:** [E0](../relatorios/E0_auditoria.md), [E1](../relatorios/E1_inventario.md), [E2](../relatorios/E2_protocolo.md), todos na revisão 2.

## Resumo executivo

1. **Produção [F]:**
   - LLM `RedHatAI/Qwen3.5-9B-FP8-dynamic` na revisão **`b7b02b9`** (o perfil cita a `790f057`), vLLM 0.33.0, a 0,45 da RTX 5090 (31,84 GiB);
   - processo do vLLM com 15.196 MiB (14,84 GiB); KV de 15.701 tokens;
   - Whisper `large-v3` em `int8_float16` na 5090 (2.402 MiB), confirmado pelo log de subida;
   - `max_sessoes` = 4;
   - 1.590 testes passam.
2. **Exclusividade Pegasus × SciTech:** requisito definitivo (E0, §3.1). O mecanismo de exclusão em 4 camadas está proposto, não implementado (E0, §3.2).
3. **Painel orçamentário:** um protótipo de demonstração ligado ao vLLM do Pegasus por túnel SSH, que depende do nome do modelo e do formato das ferramentas. Não há uso permanente no servidor (E0, §7).
4. **Erro corrigido:** a contagem de turnos por caminho da revisão 1 era inválida. O caminho executado não pode ser reconstruído dos registros, e por isso foi proposta a instrumentação (E2, §7).
5. **Candidatos:**
   - 1ª rodada: B0, B1, 9B NVFP4, 27B AWQ, Qwen3.6 35B-A3B e S5-nano (multimodal no formato, com a qualidade visual a demonstrar);
   - 2ª rodada: Gemma 4 26B-A4B, Ministral 3 8B e 14B, Gemma 4 12B, E4B e 31B (opcionais);
   - exploratórios: Qwen4 (sem espaço para o Whisper no pico medido por terceiros) e Nemotron Bolt (OpenMDW-1.1, código externo).

   Revisões fixas e 34 referências reconferidas (E1).
6. **Método:**
   - B0 × B1;
   - condições A1, A2 e B;
   - estatística por caso (Clopper-Pearson, bootstrap agrupado, pareamento, não inferioridade);
   - latência por caminho;
   - KV dimensionado pelo uso real;
   - energia em 5 componentes;
   - fases F1 a F4 com critérios prévios.

   As metas de 98% e 99% exigem ampliar a I3 para 240 casos e a I4 para 300, ou reclassificar as metas (E2, §14).

## Questões que precisam de decisão

- **Q1:** o responsável pela exclusividade e a adesão do SciTech à trava.
- **Q2:** as janelas (opções J1, J2 e J3, E2, §17).
- **Q4:** venv isolado (não previsto nas rodadas 1 e 2).
- **Q5:** os downloads progressivos (~70 GB e depois ~120 GB de pico).
- **Q6:** os avaliadores e a ampliação de I3 e I4.
- **Q8:** a aprovação do desenho da instrumentação.
- **Q9 (nova):** a coleta de tokens por pedido na produção.
- A meta do caminho determinístico, com a discordância parcial em [resposta_parecer_A.md](resposta_parecer_A.md).

## Próximos passos depois da aprovação

1. Escrever as baterias e a rubrica antes de qualquer execução.
2. Implementar a instrumentação aprovada, em commit separado.
3. Escrever os scripts de verificação antes das janelas e a vigia.
4. Downloads da 1ª rodada.
5. E3 (fase F1).
