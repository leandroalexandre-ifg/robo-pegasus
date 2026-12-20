# Checkpoint A — Relatório para auditoria (etapas 0, 1 e 2)

- **Data:** 2026-12-20.
- **Branch:** `experimentos/selecao-llm`.
- **Commit de referência do Pegasus:** `05558ce2d4eb883974521f5fb68479bf439a87c7`.
- **Entregáveis:** [E0](../relatorios/E0_auditoria.md), [E1](../relatorios/E1_inventario.md), [E2](../relatorios/E2_protocolo.md).

## Resumo executivo

1. **Produção hoje [F]:**
   - Qwen3.5 9B FP8 (`RedHatAI/Qwen3.5-9B-FP8-dynamic`) no vLLM 0.33.0, torch 2.14 e CUDA 13.0, a 0,45 da RTX 5090.
   - Processo do vLLM com 15,2 GB; KV para 15.701 tokens, o que dá "1,92×" sequências de 8.192.
   - Whisper large-v3 (int8_float16) com 2,4 GB.
   - Thinking desligado; parser `qwen3_coder`; visão com até 4 imagens de 512 px.
   - 1.590 testes passam.
2. **Premissas do pedido com problema:**
   - (a) "Pegasus e SciTech nunca simultâneos" contradiz o dimensionamento atual. O SciTech estava inativo na hora da auditoria, mas pode subir sob demanda.
   - (b) O vLLM do Pegasus também deve servir o painel orçamentário, então as janelas de teste derrubam os dois.
   - (c) **O Qwen4 35B-A3B não roda em nenhum vLLM lançado** e o menor checkpoint em 4 bits tem ~47 GB.
   - (d) Os demais nomes existem, com ids exatos no E1. O "Gemma 4 12B Unified" é o `google/gemma-4-12B-it`, e o Ministral 3 Instruct oficial já é FP8.
   - (e) Com 100 casos não se demonstra uma meta de 99%: são precisos ~300 sem falha (E2, seção 13).
3. **A métrica de cache em produção (91,8%) está inflada pelos pedidos de aquecimento.** Ela não serve de linha de base: é preciso medir por pedido.
4. **O sistema integrado corta as respostas em 2 frases.** A aderência ao limite só pode ser medida na avaliação isolada, que ainda não existe e será criada.
5. **Candidatos propostos** (sem antecipar vencedor):
   - Rodada 1: 9B FP8, 9B NVFP4, 27B AWQ, Qwen3.6 35B-A3B (4 bits) e **S5-nano** (Maritaca, PT-BR, achado na prospecção).
   - Rodada 2: Gemma 4 26B-A4B, 12B, E4B e 31B; Ministral 3 14B e 8B.
   - Excluídos: Qwen4, Inkling 2 Mini e LFM2.5, com os motivos no E1.
6. **Riscos técnicos verificados:**
   - bugs abertos de NVFP4 MoE e MTP no sm_120, um deles regressão do 0.33.0;
   - parser `gemma4` com saídas vazias sob concorrência com ferramentas;
   - o vLLM 0.35 rejeita o `--prefix-match-unit` da produção em alguns casos. **Não atualizar a produção.**

## Itens do roteiro de auditoria

1. **Objetivo:** auditar o estado atual, inventariar os candidatos e fixar o protocolo antes de qualquer medição.
2. **Hipóteses:** H1 a H6 (E2, seção 1).
3. **Procedimentos:** E0, seção 1 (somente leitura no servidor) e E1 (consulta a fontes primárias, sem download).
4. **Arquivos examinados:** E0, seção 1.
5. **Criados:** `experimentos/selecao_llm/` (README, E0, E1, E2 e este relatório). Nenhum arquivo do Pegasus foi modificado.
6. **Comandos:** `nvidia-smi` (consultas), `systemctl --user is-active`, `curl` em `/metrics`, `/status` e na porta do Ollama, `journalctl --user` (leitura), `importlib.metadata`, `df`, `du`, `git log/status/fetch`, `pytest -q`. Nada que escreva fora de `experimentos/`.
7. **Referências:** commit `05558ce`; issues do vLLM listadas no E1, seção 6.
8. **Evidências:** E0, seções 2 a 6 (logs e métricas transcritos, com a origem).
9. **Resultados:** não há resultados experimentais nesta etapa.
10. **Inconsistências:** E0, seção 8 (D1 a D8) e E1, seções 1 e 3.
11. **Limitações:**
    - A compatibilidade dos checkpoints é documental: nenhum foi carregado.
    - A configuração efetiva do Whisper não foi confirmada por log recente (pendência do E0, seção 5).
    - Os registros de turnos misturam modelos.
12. **Decisões:**
    - Isolar os experimentos com outra porta, outro `HF_HOME` e o branch experimental (E2, seção 3).
    - Excluir o Qwen4 da Rodada 1.
    - Incluir o S5-nano.
13. **Justificativas:** nos documentos, junto de cada decisão.
14. **Aprovação:** ver abaixo.
15. **Próximos passos (depois da aprovação):**
    - escrever as baterias I1 a I6 e a rubrica antes de rodar qualquer modelo;
    - mudança mínima no registro do turno para gravar o caminho executado;
    - script de verificação antes de cada janela;
    - downloads em `/data`;
    - E3 (viabilidade: carga, memória e um teste curto de ferramentas e visão por modelo).

## Questões que precisam de aprovação

- **Q1:** Confirmar a regra "Pegasus e SciTech não rodam juntos" e quem garante que o SciTech e o Ollama não sobem durante as janelas.
- **Q2:** Autorizar janelas com a produção desligada, o que também desliga o painel orçamentário. Estimativa: ~5–7 h de GPU por modelo, ou ~60 h no total sem a redução da seção 14 do E2. Quais horários?
- **Q3:** Aprovar a lista de candidatos e as exclusões (Qwen4, Inkling, LFM2.5). Incluir o Nemotron Bolt (plugin externo, licença OpenMDW)?
- **Q4:** Autorizar, se for o caso, um venv separado com um vLLM mais novo (0.35 ou nightly), só para candidatos que exigirem. A proposta atual é não precisar dele.
- **Q5:** Downloads de até ~200 GB em `/data/projects/leandro/robo-pegasus-experimentos/modelos/` (407 GB livres hoje).
- **Q6:** Avaliadores humanos para a avaliação cega (no mínimo 2), e se o tamanho de amostra da seção 13 do E2 (~300 casos por meta de 99%) é aceito ou se se adota a redução da seção 14.
- **Q7:** Uso de imagens encenadas pela equipe na bateria de visão, sem rostos de estudantes.
- **Q8:** Mudança pequena no código do Pegasus (registrar o caminho executado em cada turno) num commit separado do branch experimental.
