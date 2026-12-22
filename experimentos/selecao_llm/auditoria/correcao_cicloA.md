# Correção do ciclo A: prontidão da produção no R7

**Autoria:** Leandro Alexandre Freitas.
**Data:** 21/12/2026.
**Autorização:** "Correção do ciclo A", referência `b5aae08`.
**Correção:** commit `ebb45e6`, branch `experimentos/selecao-llm`.
**Evidências:** [`evidencias_ensaios/correcao_cicloA/`](evidencias_ensaios/correcao_cicloA/), com `SHA256SUMS_correcao_cicloA`.
**Resultado histórico preservado:** a 1ª execução continua reprovada, com 10 de 12 critérios. Ficaram sem nenhuma alteração:
- o relatório ([`relatorio_cicloA.md`](relatorio_cicloA.md));
- o veredito (`veredito_ciclo_a.json`);
- o `janela_estado.json` no servidor;
- as evidências em `cicloA/`, que continuam batendo com o `SHA256SUMS_cicloA`.

## 1. O que mudou

Os itens abaixo seguem a numeração da autorização.

### Item 2: prontidão da produção (`scripts/janela.py`, `aguardar_prontidao`)

Depois do R6, o R7 espera a produção ficar pronta antes de qualquer checagem. A espera cobre só as unidades que estavam ativas no R0:
- o `/health` do vLLM da produção (`127.0.0.1:8101`), se o `pegasus-llm` estava ativo no R0;
- o `llm.disponivel` no `/status` da API, se a API e o LLM estavam ativos no R0. Com só a API ativa, basta o `/status` responder;
- a estabilidade das unidades: todas `active`, com o mesmo MainPID e o mesmo NRestarts registrados logo depois da subida.

**Limites de tempo:**
- O prazo global é de 180 s (`LIMITE_PRONTIDAO_S`), medido no relógio monotônico (`amb.agora`).
- Cada consulta usa `--max-time` de até 5 s, nunca além do tempo que resta. Sem 1 s de sobra, a consulta não é feita.

**Fim antecipado:** um reinício inesperado (MainPID ou NRestarts diferentes) ou uma unidade que sai do ar encerra a espera na hora, sem esperar o prazo.

**Exclusividade e impedimento** são conferidos:
- a cada volta da espera;
- na saída da espera;
- imediatamente antes e imediatamente depois do turno de teste.

Em conflito, a contenção de sempre age só sobre o Pegasus: as unidades que o R6 subiu são paradas, com a parada confirmada. O terminal fica `desligada_por_conflito` ou, sem confirmação da parada, `desligamento_nao_confirmado`, e o impedimento é gravado.

Também mudou o `verificacao_funcional`:
- duas checagens novas: `pronta_no_prazo` e `unidades_estaveis`, esta depois do turno;
- com a prontidão vencida, o turno de teste não roda, porque a falha já está decidida;
- todo R7 registra o estado real dos serviços (`servicos`).

### Item 3: estado final

- O terminal `restaurada` só é gravado com o R7 em **sucesso**, junto com o marco `producao_funcional`. Unidades `active` no systemd não bastam.
- Uma falha ou o fim do prazo dá o terminal novo `restauracao_nao_validada`:
  - o estado real dos serviços vai ao registro e ao `ALERTA`: unidades, MainPID, NRestarts, `/health` e LLM na API;
  - a produção fica como está: nada é parado nem subido de novo;
  - o terminal entra em `RECUSADOS`, então nenhuma janela nova começa e só a recuperação do coordenador sai dele;
  - nenhuma recuperação automática é tentada de novo (o caminho automático com terminal gravado não age).

### Item 4: indisponibilidade (`scripts/conferir_ciclo.py`)

- O C13 e o orçamento medem do R2 até o `producao_funcional`.
- Uma janela sem esse marco não tem medida:
  - o C13 é falso;
  - o `orcamento` responde `ok: false`;
  - os tempos medidos entram por `--tempos`, novo nome de `--manutencao`, que continua aceito.
- **Orçamento histórico** (`orcamento_corrigido.json`):
  - P4: 2,13 min; P4b: 0,87 min;
  - 1ª execução do ciclo A: 2,6 min (`tempos_cicloA_1.txt`: R2 às 00:12:01 → `/health` e LLM na API às 00:14:37 UTC);
  - **total: 5,6 min, saldo de 264,4 min**, com os 45 min de reserva preservados;
  - os ciclos A e B cabem, e a `--duracao-min` da janela principal fica em 187.

### Documentação

- O plano (`plano_janela_1.md`) foi atualizado: C1, C2 e C13 (§4), comando do orçamento (§3 e §5) e rollback (§6, itens 1, 1a e 2).
- O plano citava um `--adicional-min` que nunca existiu no código. O texto agora corresponde ao código.

## 2. Testes (item 5)

**Simulador** (`testes/test_janela.py`), que ganhou:
- carga demorada do vLLM: `active` no start, `/health` só depois de N consultas;
- API sem o LLM com o vLLM saudável;
- MainPID e NRestarts por unidade, com `reiniciar` para o reinício pelo systemd.

No simulador da P4 saiu uma reescrita de MainPID que ficou redundante. O executor da P4 não mudou.

**Regressão nova** (`testes/test_correcao_ciclo_a.py`, 14 testes):

| Exigido | Teste |
| --- | --- |
| Unidade ativa com o vLLM ainda carregando | `test_unidade_ativa_com_vllm_carregando_nao_e_produção_pronta`: 10 consultas sem resposta; o turno só roda depois do `/health` |
| Recuperação bem-sucedida após carga demorada | `test_recuperacao_apos_carga_demorada_aprova_os_12_criterios`: ciclo A completo, 12 de 12 |
| API indisponível com o vLLM saudável | `test_api_sem_llm_com_vllm_saudavel_nao_valida_e_nao_derruba_a_producao`: `restauracao_nao_validada`, turno não executado, estado real e ALERTA, nada parado depois da subida, nenhuma tentativa automática nova |
| Fim do prazo da recuperação | `test_prazo_global_de_180_s_com_consultas_limitadas_pelo_que_resta`: espera ≤ 180 s; a última consulta tem `--max-time 4` (o que restava) |
| Reinício inesperado de uma unidade | `test_reinicio_inesperado_durante_a_espera_encerra_sem_esperar_o_prazo` e `test_reinicio_inesperado_durante_o_turno_reprova` |
| Conflito durante a espera ou o turno | `test_conflito_durante_a_espera_contem_so_o_pegasus`, `test_conflito_durante_o_turno_contem_so_o_pegasus` e `test_exclusividade_antes_e_depois_do_turno` |
| Medição correta da indisponibilidade | `test_indisponibilidade_vai_ate_a_confirmacao_funcional` (13,0 min, com a carga incluída), `test_recuperacao_nao_confirmada_nao_conta_como_concluida` e `test_janela_historica_sem_marco_funcional_entra_pelos_tempos_medidos` (2,6 min; 5,6 min usados e 264,4 de saldo) |
| Estado original das unidades (R0) e bloqueio | `test_espera_respeita_o_r0` e `test_restauracao_nao_validada_bloqueia_janelas_e_so_o_coordenador_sai` |

**Expectativas antigas atualizadas**, cada uma com a justificativa no teste:
- `test_r7_turno_que_falha_e_falha`: era `restaurada`, agora é `restauracao_nao_validada`;
- `test_r7_status_indisponivel_e_inconclusivo`: a API que não responde agora esgota a prontidão e dá `falha` (antes: `inconclusivo` e `restaurada`).

Nenhum outro teste mudou de expectativa.

**Suíte completa:**
- no servidor, com o clone em `ebb45e6`: **365 passed**, contra 351 antes. O ruff passa no check e no format (`pytest_ebb45e6.txt`, `ruff_ebb45e6.txt`);
- no Mac: 327 passed (sem os testes que exigem o ambiente do servidor).

## 3. ALERTA anterior (item 6)

1. **Preservado nas evidências:** `cicloA/execucao/ALERTA`, coberto pelo `SHA256SUMS_cicloA` e com sha256 `62f671ab…` igual ao arquivo do servidor.
2. **Integridade da produção confirmada antes de arquivar**, só com leituras (`integridade_antes_do_arquivamento.json`, 00:39 UTC):
   - as três unidades estão `active`, com os mesmos MainPID da restauração (3008995, 3009028, 3008948) e `NRestarts=0`;
   - `/health` e LLM na API ok;
   - `integridade_do_r0` está vazia, e os argumentos do vLLM e o modelo são iguais aos do R0;
   - checkout em `fc3c4bf`;
   - exclusividade LIVRE; na 5090, só a API (2.400 MiB) e o vLLM (14.830 MiB).
3. **Arquivado:** o arquivo foi movido para `$EXP/alertas_arquivados/ALERTA_20261222-001201-0a1451.txt`, sem mudar o conteúdo. Ao lado ficou `.resolucao.txt`, que registra a ocorrência, a correção, a conferência e o sha256. `$EXP/ALERTA` não existe mais.

A janela histórica continua `restaurada` e `encerrada`, sem impedimento. Ela não bloqueia uma nova execução: a repetição do ciclo A depende só da autorização.

## 4. Restrições cumpridas

- A produção não foi alterada; a única ação nela foi a leitura do item 3.
- Dependências e modelos não mudaram.
- E0, E1, E2 e P4 não foram repetidos.
- O ciclo B não foi iniciado.
- O SciTech Ear não foi tocado: só a verificação passiva de exclusividade (`systemctl is-active` e `nvidia-smi`).

## 5. Riscos residuais

- **Recuperação mais longa no pior caso:** a espera e o turno de teste somam até cerca de 6 min ao R7. O C13 do ciclo A (25 min) e a folga da guarda (15 min) comportam esse acréscimo. A previsão do ciclo A sobe de ~2 para ~3 min reais.
- **Validação só no simulador:** a correção ainda não rodou de verdade. A repetição do ciclo A é a validação real.

**Próximo passo:** aguardar a autorização para repetir o ciclo A. O pior caso é de 25 min, e o saldo de 264,4 min comporta.
