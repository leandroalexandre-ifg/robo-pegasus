# Verificações antes da manutenção da P4 (condições do coordenador de 2026-12-21)

**Autoria:** Leandro Alexandre Freitas.
**Data:** 2026-12-21. **Branch:** `experimentos/selecao-llm`; mudança da P4 nos branches `manutencao/p4-revisao-9b` e `manutencao/p4-reversao` (sem merge).
**Situação:** as verificações sem efeito na produção foram feitas. **Ficam abertas:** a designação do responsável pela exclusividade (AU4), a confirmação da data e o envio do aviso (AU5), e a autorização operacional expressa da manutenção.

## 1. Condição 1: comparação só dos nomes das variáveis

Nomes extraídos por `sed` (o que vem antes do `=`), sem ler, imprimir, copiar ou registrar valores. Evidência: `evidencias_ensaios/condicoes_p4/nomes_variaveis.txt`.

- `pegasus.env`: 19 nomes. `experimento.env`: 46. Em comum: 17.
- O `llm.env` (perfil versionado, sem segredos) tem `PEGASUS_MODELO`, `PEGASUS_LLM_GPU_UTIL` e `PEGASUS_LLM_ARGS`.

| Nome | Onde | Divergência | Impacto |
| --- | --- | --- | --- |
| `PEGASUS_PORTA_LLM` | só no `pegasus.env` | proposital | **nenhum**. A API usa `PEGASUS_LLM_URL` (`config.py`), que o experimento define para a porta 8111; a porta só serve ao `pegasus-status` e à unidade da produção |
| `PEGASUS_TRANSPARENCIA_CHAVE` | só no `pegasus.env` | proposital (segredo) | **nenhum**. Usada só pelo coletor do Portal da Transparência (`coletar_transparencia.py`); a API experimental usa o banco fictício |
| `PEGASUS_LLM_ARGS`, `PEGASUS_LLM_GPU_UTIL` | só no `llm.env` | não passam pelo `experimento.env` | **nenhum**. O roteiro repete os argumentos na linha do vLLM experimental, e um teste novo os prende à unidade e ao perfil versionados (`test_args_do_vllm_experimental_iguais_aos_da_producao_versionada`) |
| 29 nomes só no `experimento.env` | — | isolamento (caches, `TMPDIR`, `XDG_*`, `PYTHONPATH`, portas, banco fictício) e 10 funcionais que a produção deixa no padrão do código | **nenhum**. Os funcionais trazem o valor efetivo da produção, lido do resumo de configuração da execução atual da API |
| 17 nomes em comum | — | `PEGASUS_TABLETS` e `PEGASUS_PORTA_API` diferentes por desenho; os demais vêm do resumo da execução atual (conferido: igual fora os tokens) ou são o mesmo dispositivo e o mesmo cache | **nenhum** |

**Conclusão:** nenhum nome funcional da produção falta no experimento. O risco residual R-1 do relatório anterior fica **fechado**.

## 2. Condição 2: token do cliente do R7

- O token vai no corpo da mensagem `hello` pelo WebSocket local. Não vai na URL nem na linha de comando, e o cliente não o imprime: as mensagens de erro mostram a URL, que não o contém.
- A janela registra nos eventos só o caminho do `turno_r7.sh`. Da saída do cliente, guarda só o número da sessão.
- Na validação da instrumentação, os tokens `exp-*` passam pelo ambiente do processo, nunca pelos argumentos.
- O `turno_r7.sh --verificar` carregou o ambiente como no R7, num ambiente limpo (`env -i`), e só confirmou que há token de teste, sem conectar. A saída tem 34 bytes: "token de teste: presente" e o código 0 (`evidencias_ensaios/condicoes_p4/turno_r7_verificar.txt`). O `pegasus.env` carrega sem erro sob `set -u`.

## 3. Condição 3: itens antes da manutenção

| Item | Situação | Onde |
| --- | --- | --- |
| Procedimento operacional definitivo | **pronto**: 13 passos com critério de passagem, registro de tempos, mudança e reversão prontas em branches | [`procedimento_P4.md`](procedimento_P4.md) |
| Critérios de sucesso e de rollback | **confirmados**: 4 critérios de sucesso, operacionais (§4 abaixo); rollback por fast-forward para o revert e sucesso do rollback pelo `validar_p4 antes` | `procedimento_P4.md` §5 |
| Responsável pela exclusividade (AU4) | **aberto: designação do coordenador.** Não cabe a mim escolher a pessoa. Se o coordenador quiser, o próprio operador, Leandro Alexandre Freitas, pode acumular a função; a ressalva é que não há verificação independente | §6 |
| Agendamento e aviso prévio (AU5) | **proposta pronta; falta confirmar a data e enviar o aviso** | §6 |
| Viabilidade da recuperação | **demonstrada sem reiniciar a produção**. A reversão está pronta e deixa o perfil idêntico ao da `main`. As duas configurações resolvem, offline, para o mesmo snapshot. O vLLM aceita as duas linhas de comando. O cache não muda. As subidas reais medidas levam de 41 a 70 s | `procedimento_P4.md` §6; `evidencias_ensaios/P4/viabilidade/` |

**Evidência operacional que pesa no rollback.** Em 16/12, ao ligar a visão, o vLLM a 0,45 falhou seis vezes por falta de memória para o cache KV. A P4 não muda a memória (os pesos e a configuração são os mesmos). Mesmo assim, o procedimento tem exclusividade antes de cada subida, `reset-failed` e tratamento explícito para uma subida que falhe (conflito ou rollback).

## 4. Condição 4: aprovação da P4 por evidência operacional

A aprovação depende do `validar_p4 depois` **com a produção reiniciada de verdade** e com:
- pedidos reais de texto, ferramenta e imagem;
- turno de teste pela API;
- linha do engine da execução nova;
- `NRestarts=0` e o log da execução sem `ERROR`;
- o pedido do painel feito pelo responsável dele;
- a indisponibilidade medida.

As verificações passivas e os testes simulados de hoje servem só de linha de base e de demonstração de viabilidade. Nenhum deles conta para a aprovação.

## 5. Condições 5 a 9

- **5 e 6 (encadeamento):** impostas também no código. O `ciclo_b` só monta os passos com o veredito do A aprovado integralmente, e a `principal` só com A e B. A recusa vem antes do R0, e um teste a cobre.
- **Correção da contagem de critérios:** a condição 6 fala em "11 critérios". A tabela do plano tinha 11 linhas, mas uma agrupava três verificações (C3 sem impedimento, C4 encerrada, C5 supervisão encerrada). O código sempre conferiu **12 condições no ciclo A** (e 13 no B). Agora elas estão numeradas de C1 a C13 no plano (§4) e na lista do código, conferida por teste. Entendo a condição 6 como a aprovação de **todas** as 12; nada foi retirado.
- **7 (orçamento):** o `conferir_ciclo orcamento` usa só tempos medidos: os marcos da manutenção (falha sem eles) e o histórico de cada janela. A saída inclui `cabe_com_reserva`: uma intervenção só começa se o seu pior caso couber sem tocar nos 45 min.
- **8 (rastreabilidade):**

  | Commit | Conteúdo |
  | --- | --- |
  | `9416599` | preparação |
  | `2360511` | correção do R0 |
  | `d3705eb` | relatório e evidências |
  | `3eed22f` | código das condições |
  | este commit | documentos e evidências |
  | `23feeb4` e `5b190bc` | P4 e reversão, nos branches `manutencao/*` |

  Todos com autoria de Leandro Alexandre Freitas. As evidências estão em `evidencias_ensaios/{condicoes_p4,P4/viabilidade}`, com `SHA256SUMS_condicoes_p4`.
- **9 (292 × 293):** são dois commits diferentes, e as duas contagens estão certas:

  | Commit | Testes | O que mudou |
  | --- | --- | --- |
  | `9416599` | 292 aprovados | — |
  | `2360511` | 293 aprovados | +1 teste de regressão, `test_b_args_do_vllm_vem_da_execucao_atual_e_nao_das_ultimas_linhas` |

  Reproduzido hoje no servidor, um worktree temporário por commit (`evidencias_ensaios/preparacao_j1/contagem_por_commit.txt`).

  **Falha de registro, minha:** a primeira execução (292) gravou em `preparacao_j1/pytest.txt`, e a segunda (293) sobrescreveu o arquivo. Por isso a evidência guardada mostrava só 293. Daqui em diante, cada execução da suíte grava num arquivo próprio, com o commit no nome.

  Com os testes das condições (`3eed22f`), a suíte tem **298**. Com o ajuste do orçamento neste commit, **299**.

## 6. Agendamento e aviso (AU5): proposta para confirmar

- **Data proposta:** quarta-feira, 23/12/2026, às 22h. Isso dá 24 h de aviso depois da autorização e fica fora da coleta semanal (terça, 02:30) e do horário de uso. Duração reservada: 30 min de relógio, com até 10 min de produção fora do ar.
- **Destinatários:** os responsáveis pelos tablets do piloto e o responsável pelo painel orçamentário. Envio pelo operador, por e-mail. Nada é enviado sem a sua confirmação da data.
- **Momentos:** pelo menos 24 h antes; 30 min antes; na conclusão.
- **Texto-modelo:**

  > Manutenção programada do Robô Pegasus: em 23/12/2026, das 22h às 22h30, o servidor de linguagem será reiniciado para fixar a versão do modelo. Durante até 10 minutos, o robô ficará sem responder e o painel orçamentário sem respostas do modelo. Não é preciso fazer nada; avisaremos quando terminar. Contato: Leandro Alexandre Freitas.

## 7. Produção e restrições nesta etapa

- **Produção:** igual antes e depois. A `main` continua em `05558ce`, sem alterações locais. MainPIDs 2828499, 2934072 e 2816844, com `NRestarts=0`. Na 5090: 15196 MiB e 2402 MiB.
- **Nesta etapa não houve:**
  - reinício ou parada;
  - pedido de inferência (nem na produção nem experimental);
  - carga na GPU (a resolução dos snapshots e o parser do vLLM rodaram na CPU, offline);
  - download;
  - leitura de valores do `pegasus.env`;
  - contato com o SciTech Ear;
  - repetição de E0 a E2;
  - E3 ou E4;
  - merge na `main`.

## 8. O que falta para a manutenção da P4

1. Designação formal do responsável pela exclusividade da GPU (AU4).
2. Confirmação da data e do horário (proposta: 23/12, 22h) e envio do aviso, com a confirmação do responsável pelo painel (AU5).
3. A sua autorização operacional expressa da manutenção.
