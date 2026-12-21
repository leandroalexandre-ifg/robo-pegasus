# Plano operacional por pontos de controle

- **Revisão 4** (2026-12-20, ponto de controle A1): pedido pelo terceiro parecer do auditor (P3.7 e P3.8).
- **Nada aqui está autorizado.** Cada ponto de controle só começa com o parecer do auditor sobre o anterior **e** a autorização expressa do coordenador.
- **SciTech Ear, fora do escopo:** sobre ele, só `systemctl --user is-active` das unidades conhecidas e o `nvidia-smi`.

## 1. Pontos de controle

| Ponto | Conteúdo | Usa a GPU? | Para a produção? | Entrega | Depende de |
| --- | --- | --- | --- | --- | --- |
| **A1** | correções documentais finais (esta revisão) | não | não | revisão 4 dos documentos | parecer final do auditor |
| **A2** | instrumentação, scripts experimentais e testes automatizados; venv isolado; casos da F1; bateria V selada | não | não | commits no branch experimental, testes passando, relatório A2 | autorização do coordenador (lista na §5) |
| **B** | viabilidade técnica da 1ª rodada (F1), validação da instrumentação, verificação dos marcadores e ensaio da recuperação | sim | sim, em janelas | E3 (viabilidade) | parecer sobre o A2 e autorização |
| **C** | F1 da 2ª rodada e triagem (F2) | sim | sim | E4 (triagem) | parecer sobre o B, baterias prontas e autorização |
| **D** | avaliação aprofundada (F3), concorrência, memória, cache, H4 e energia | sim | sim | E5 e E6 | parecer sobre o C e autorização |
| **E** | otimização (F4), validação na bateria V e recomendação | sim | sim | E7 e E8 | parecer sobre o D e autorização |

Nenhum ponto de controle autoriza o seguinte. O merge na `main` e qualquer mudança na produção (incluindo a troca do modelo) ficam fora de todos eles e exigem uma autorização à parte.

## 2. Plano da primeira etapa experimental

A "primeira etapa experimental" é o par **A2 → B**. O A2 prepara tudo sem tocar na GPU nem na produção. O B é a primeira janela.

### 2.1 Ponto de controle A2 (sem GPU, sem indisponibilidade)

| # | Tarefa | Onde | Critério de conclusão |
| --- | --- | --- | --- |
| A2.1 | Instrumentação do `Turno` (E2, §7.1): `execucao` com caminho, componentes e resultado; tempos de prévia, confirmação, áudio intermediário e informativo; `previa_cancelada`; `interrompido`; tokens por chamada | `servidor/app/pipeline/turno.py`, `sessao.py`, `registro.py`, no branch experimental | testes novos por caminho, falha e evento; toda a suíte passando no servidor (só CPU); **sem efeito na produção** (não há merge) |
| A2.2 | `verificar_exclusividade` (E2, §4.2) | `experimentos/selecao_llm/scripts/` | testes com saídas simuladas de `systemctl` e `nvidia-smi`: todos os estados (`inactive`, `active`, `activating`, `deactivating`, `failed`, vazio), timeout, erro, UUID ausente, processo alheio. Só `inactive` em ambas e nenhum PID alheio no UUID dá LIVRE |
| A2.3 | Script da janela com R0 a R8 (E2, §4.3), unidades `pegasus-exp-*` e `pegasus-sup-*`, `trap` e guarda | idem | testes com `systemctl` e `nvidia-smi` simulados cobrindo cada caminho de R6: LIVRE, CONFLITO, INCONCLUSIVO e conflito depois da subida. **Nenhuma execução real no A2** |
| A2.4 | Vigia, coletor de `nvidia-smi` a 5 Hz e de `/metrics` a 1 Hz | idem | testes com dados simulados |
| A2.5 | `bateria_isolada.py`, dublê de ferramentas, extensão do `scripts.carga`, `cego.py` | idem | testes contra um servidor falso compatível com a API do OpenAI |
| A2.6 | Venv isolado `$EXP/venvs/base` (E2, §4.1), **se autorizado** | servidor, em `/data` | `uv pip sync` a partir do lock congelado da produção; `python -c "import vllm, torch"` com as versões da produção; o `.venv` da produção intacto (hash do `uv pip freeze` antes e depois) |
| A2.7 | Casos da F1 (10 de texto, 5 de ferramenta, 3 de visão, 3 de JSON) e imagens encenadas autorizadas | `datasets/` | revisados por 2 pessoas |
| A2.8 | Bateria V escrita e selada (E2, §6.2) | fora do branch, com o coordenador | sha256 e contagens no Git |
| A2.9 | Relatório A2 | `auditoria/` | entregue ao auditor |

As baterias completas (940 casos) são escritas em paralelo, a partir do A2. Elas precisam estar prontas antes do C, não do B.

### 2.2 Ponto de controle B (1ª janela)

**Configurações:** B0, B1, 9B NVFP4, 27B AWQ, Qwen3.6 35B-A3B e S5-nano.
- B0, B1 e o 27B AWQ já estão em `modelos/` e são só lidos.
- Os outros três são baixados **antes** da janela para `$EXP/modelos/`, sem parar a produção.

**Sequência da janela:**
1. `verificar_exclusividade`. Se não der LIVRE, a janela é cancelada antes de qualquer outra coisa.
2. R0 (registro do estado), R1 e R2 (desligar a produção).
3. **Ensaio da recuperação** com o vLLM experimental da B1:
   - subir;
   - interromper o script de propósito, para testar o `trap`;
   - conferir R5 e R6 com a verificação;
   - repetir deixando a guarda disparar. *(Checkpoint B: a guarda é a duração + 15 min no código; o "5 min" foi substituído por `--duracao-min 5`, com disparo aos 20 min. Ver `plano_janela_1.md`.)*
   - **Se o R6 não restaurar como previsto, a janela termina e o problema vai ao relatório.**
4. Validação da instrumentação (E2, §7.1) com a API experimental e a B1.
5. Verificação empírica dos marcadores de cache (E2, §11) com a B1.
6. F1 de cada configuração (E2, §3.1), em quadrado latino entre as janelas, com a B1 no começo e no fim. Medidas de memória com o pico do Whisper (E2, §9.1).
7. R5, R6 (com a verificação), R7 e R8.

**Janelas:** 2 diurnas curtas de 3–4 h (J3) ou 1 noturna (J1).

**Critério de parada imediata:**
- conflito ou resultado inconclusivo da vigia;
- OOM que afete o Whisper experimental;
- qualquer hash de R0 alterado;
- falha do ensaio da recuperação.

**Entregável:** E3 (viabilidade), com os resultados da F1, a memória por componente, a validação da instrumentação, o resultado dos marcadores e o relatório de cada janela.

## 3. Estimativa de recursos por ponto de controle

**Premissas:**
- reinício do vLLM: ~10 min [E], a confirmar no B;
- sobrecusto por janela: ~35 min (R0–R2 e R6–R8);
- F1: 0,5–0,75 h por configuração;
- F2: ~1,8 h por configuração (200 casos em A1, I6 isolada e integrada, 30 turnos de latência, recarga);
- F3: ~6–7 h por configuração;
- H4: 14 blocos × (45 min de medição + 5 de preparação + 10 de reinício + 2 de coleta) ≈ 14,5 h;
- ensaio de energia ocioso: 8 blocos × 33 min ≈ 4,4 h;
- C0 a C7: ~6 h;
- F4: ~3–4 h por configuração, mais ~1 h de bateria V por configuração.

| Ponto | GPU (h) | Produção indisponível (h) | Downloads | Esforço humano (h) | Composição |
| --- | --- | --- | --- | --- | --- |
| A1 | 0 | 0 | 0 | ~4 | revisão documental e leitura do coordenador |
| A2 | 0 | 0 | ~6–8 GB (pacotes do venv; 11 GiB em disco) | ~55–75 + ~12 | instrumentação ~12–16; scripts e testes ~30–40; revisão do coordenador ~6–8; casos da F1 ~3; relatório ~4; bateria V ~12 |
| B | ~6–7 | ~7–8 | ~39–41 GB | ~14 | F1 de 6 configurações ~3–4,5 h; validação da instrumentação ~1 h; marcadores ~0,5 h; ensaio da recuperação ~1 h. Humano: acompanhamento ~8, relatório E3 ~6 |
| C | ~20–23 | ~23–26 | ~53–88 GB | ~50–60 + ~20 | F1 da 2ª rodada ~2–4,5 h; F2 de ~10 configurações ~18 h. Humano: baterias completas ~50–60 (antes do C); visão e segurança da F2 ~8; relatório ~8; acompanhamento ~4 |
| D | ~65–70 | ~70–75 | 0 | ~45–55 | F3 de 6–7 configurações ~40–45 h; H4 ~14,5 h; energia ociosa ~4,4 h; C0 a C7 ~6 h. Humano: avaliação cega ~6–9 por avaliador (3), revisão de I4 ~6–8, análise ~12, relatórios ~8 |
| E | ~18 | ~20 | 0–5 GB | ~25 | F4 de 3 finalistas e da B1 ~14 h; bateria V ~4 h. Humano: avaliação de V ~2 por avaliador, recomendação ~15, acompanhamento ~4 |
| **Total** | **~110–120** | **~120–130** | **~100–140 GB** | **~225–265** | |

**Pico de armazenamento em `/data`:** ~85 GB no B e ~135 GB no C. Há 407 GiB livres.

**Calendário indicativo:**
- B: 1 semana;
- C: 1 semana (3 noites J1 ou 1 fim de semana J2);
- D: 2–3 semanas;
- E: 1 semana.

Os pareceres entre os pontos de controle não estão contados.

## 4. O que nunca acontece, em nenhum ponto de controle

- Qualquer ação sobre o SciTech Ear além de `systemctl --user is-active` das unidades conhecidas e do `nvidia-smi`.
- Restaurar a produção sem `verificar_exclusividade` = LIVRE, e rodar o Pegasus ao mesmo tempo que o SciTech.
- Usar a GPU0 com defeito.
- Instalar no `.venv` da produção, instalar globalmente, usar `sudo`, mudar drivers ou CUDA.
- Instalar o Qwen4 ou o Nemotron.
- Flexibilizar mecanismos de segurança do Pegasus.
- Fazer merge na `main` ou mudar a produção sem uma autorização à parte.

## 5. Autorizações administrativas ainda necessárias

| # | Autorização | Para | Quem decide | Situação |
| --- | --- | --- | --- | --- |
| AU1 | Parecer final do auditor sobre o Checkpoint A (revisão 4) | encerrar o A1 | auditor | pendente |
| AU2 | Autorização expressa para o A2: implementação no branch experimental e testes | A2.1 a A2.5 e A2.7 a A2.9 | coordenador | pendente |
| AU3 | Criação do venv isolado em `/data`, com download de ~6–8 GB de pacotes (Q4) | A2.6 | coordenador | pendente |
| AU4 | Responsável administrativo pela exclusividade e decisão sobre um mecanismo externo (Q1). Sem ele, vale só a proteção unilateral do Pegasus | antes do B | coordenador (e, se houver, a administração da infraestrutura) | pendente |
| AU5 | Janelas de indisponibilidade da produção (Q2), por ponto de controle, e o aviso aos usuários do Pegasus e ao responsável pelo painel orçamentário | B a E | coordenador | pendente |
| AU6 | Downloads e espaço em `/data` (Q5): ~40 GB no B e ~53–88 GB no C, e o registro prévio das licenças em `docs/licencas.md` | B e C | coordenador | pendente |
| AU7 | Avaliadores humanos (3) e as horas para escrever as baterias e a bateria V (Q6) | A2 a E | coordenador | pendente |
| AU8 | Uso de gravações de voz consentidas no estrato `voz_real` e na bateria V, conferindo que o consentimento cobre a avaliação. Imagens encenadas para I5, com autorização de quem aparece, sem estudantes | A2 (casos) e C a E | coordenador (e os titulares) | pendente |
| AU9 | Aprovação do desenho da instrumentação (Q8) | A2.1 | coordenador e auditor | pendente |
| AU10 | Execução das unidades transitórias `pegasus-exp-*` e `pegasus-sup-*` no `systemd --user` e do temporizador de segurança | B a E | coordenador | pendente |
| AU11 | Cada ponto de controle seguinte (B, C, D e E), depois do parecer sobre o anterior | B a E | auditor e coordenador | pendente |
| AU12 | Merge na `main`, incorporação da instrumentação na produção e troca do modelo em produção | depois do E | coordenador | fora deste plano |
