# Checkpoint A — Relatório para auditoria (etapas 0, 1 e 2)

- **Revisão 4** (2026-12-20, ponto de controle A1): correções pontuais do terceiro parecer (aprovação técnica condicionada), sobre o commit `ab3d958`. A rastreabilidade está em [resposta_parecer_A.md](resposta_parecer_A.md), na matriz 3. O plano por pontos de controle, os recursos e as autorizações estão em [plano_operacional.md](plano_operacional.md).
- **Revisões anteriores:** 3 (`ab3d958`), 2 (`516a7ba`) e 1 (`fb05fd0`).
- **Estado:** **aguardando o parecer final do auditor e a autorização expressa do coordenador.** O E3 não foi iniciado. Nada foi executado, baixado ou instalado, e a produção não foi alterada.
- **Branch:** `experimentos/selecao-llm`.
- **Commit de referência do Pegasus:** `05558ce2d4eb883974521f5fb68479bf439a87c7`.
- **Entregáveis:** [E0](../relatorios/E0_auditoria.md), [E1](../relatorios/E1_inventario.md) e [E2](../relatorios/E2_protocolo.md), E0 e E2 na revisão 4; E1 sem mudança desde a revisão 3.

## Resumo executivo

1. **Produção [F]:**
   - LLM `RedHatAI/Qwen3.5-9B-FP8-dynamic`, revisão `b7b02b9`, vLLM 0.33.0, a 0,45 da RTX 5090 (31,84 GiB);
   - processo do vLLM com 15.196 MiB e KV de 15.701 tokens;
   - Whisper `large-v3` em `int8_float16` (2.402 MiB);
   - `max_sessoes` = 4;
   - 1.590 testes passam.
2. **SciTech Ear, fora do escopo:**
   - as únicas verificações sobre ele são `systemctl --user is-active` e `nvidia-smi`;
   - a proteção é **só do lado do Pegasus** (verificação antes de subir e vigia que cancela a operação experimental). O Pegasus **não garante exclusão mútua bilateral** sem um mecanismo externo autorizado (E0, §3.2);
   - dois desvios anteriores à restrição ficam registrados sem reprodução (E0, §1.1).
3. **VAD: 320 × 750 ms resolvido:**
   - 320 ms é o silêncio no início da prévia especulativa; 750 ms é a confirmação do fim da fala;
   - em 90% dos turnos, o envio espera a confirmação. Por isso a comparação entre modelos usa a latência de processamento, e a percebida é medida diretamente (E0, §8.4 e §8.5; E2, §8).
4. **Método (revisão 3):**
   - H1 por não inferioridade pareada (escore de Tango, −3 pp, interseção-união entre I2 e I3);
   - H3 por equivalência (TOST, ±3 pp);
   - H4 pela razão do TTFT ≤ 1,10;
   - I3 = 240 e I4 = 300;
   - repetições, seeds, execuções, ordem, outliers e Holm definidos;
   - instrumentação com caminho principal, componentes e resultado;
   - memória e KV que preservam o Whisper;
   - I6 reduzida e critério visual na F2; seleção dos finalistas;
   - energia medida × estimada;
   - procedimento de recuperação (E2).
5. **Candidatos:** sem mudança na lista. Qwen4 e Nemotron continuam só exploratórios, com as unidades do Qwen4 corrigidas (E1, §4.1).
6. **Custo estimado:** substituído na revisão 4 pela estimativa por ponto de controle (item 7).
7. **Revisão 4 (A1):**
   - R6 só restaura depois de uma nova verificação de exclusividade, em qualquer caminho; inconclusivo é impedimento; memória livre nunca autoriza coexistência; supervisão separada da inferência;
   - latência da triagem corrigida (≈ 1.220 ms);
   - H4 coerente (210 pedidos por condição);
   - I6 integrada inteira;
   - bateria V reservada;
   - I4 com completude e recusa apropriada;
   - inconclusivos explícitos;
   - venv isolado proposto;
   - recursos por ponto de controle: ~110–120 h de GPU no total, a autorizar fase por fase.

## Questões que precisam de decisão

A lista completa das autorizações (AU1 a AU12) está em [plano_operacional.md](plano_operacional.md), §5. As questões abaixo correspondem a parte delas.

- **Q1:** o responsável administrativo pela exclusividade e se haverá algum mecanismo externo autorizado. Sem ele, só a proteção unilateral do Pegasus.
- **Q2:** as janelas (J1, J2 e J3; E2, §17), por ponto de controle (~7–8 h de indisponibilidade no B).
- **Q4:** venv isolado `$EXP/venvs/base` (proposto; E2, §4.1).
- **Q5:** os downloads progressivos (~40 GB no B e ~53–88 GB no C; pico de ~135 GB).
- **Q6:** os 3 avaliadores e o tempo humano (~50–60 h para escrever os 940 casos).
- **Q8:** a aprovação do desenho da instrumentação (E2, §7.1).
- **Q9:** adiada (coleta de tokens só no ambiente experimental).

## Próximos passos depois da aprovação

Ponto de controle A2, só com autorização (plano, §2.1): instrumentação, scripts e testes, venv isolado (se autorizado), casos da F1 e bateria V selada. Depois, o B (primeira janela), com nova autorização.
