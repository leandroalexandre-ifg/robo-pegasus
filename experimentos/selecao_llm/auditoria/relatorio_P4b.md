# Relatório final da P4: 2ª tentativa (fixação da revisão do 9B), aprovada

**Autoria:** Leandro Alexandre Freitas.
**Data da execução:** 21/12/2026. A troca foi das 20h41 às 20h42 e a validação, o painel e a conferência final terminaram às 20h52 (Brasília).
**Autorização:** "Autorização da segunda P4" (referências `95007d2` e `1c17741`), mais a autorização da demonstração local do IFG em Dados – PROAD para validar o painel.
**Procedimento:** [`procedimento_P4.md`](procedimento_P4.md), revisão 4, executado sem alteração de código. O executor estava no commit `1c17741` (código de `95007d2`).
**Evidências:** pasta independente da 1ª tentativa, [`evidencias_ensaios/P4b/`](evidencias_ensaios/P4b/), com somas em `SHA256SUMS_P4b`. A 1ª tentativa ([`relatorio_P4.md`](relatorio_P4.md), `evidencias_ensaios/P4/`) não foi alterada.

## 1. Resultado

**P4 aprovada.** O estado final é `p4_aprovada`, código 0, coerente com os serviços reais. A aprovação não se apoiou só no código de saída (§6).

| Item | Resultado |
| --- | --- |
| Verificações de estado | **17 de 17** |
| Testes funcionais | **4 de 4**: texto "azul"; ferramenta `calcular`; visão "Vermelho"; turno pela API registrado como teste |
| Painel orçamentário | **confirmado**: caixa de perguntas respondida pelo vLLM com a revisão fixada (§5) |
| Conferência final do journal (item 5 da autorização) | **passa**: desde o cursor original, depois dos testes e do painel, só a queda esperada da API |
| Indisponibilidade | **0,87 min** (52 s) |
| `main` | sincronizada por fast-forward com a produção |

## 2. Commits

| | Commit |
| --- | --- |
| Produção antes | `5b190bce3d092c01caa9b3e1c4a25cb573723bca` (árvore idêntica à de `05558ce`) |
| Produção depois | `fc3c4bf8c29d1f597b2294e538a57739eb8c53df` (`manutencao/p4b-revisao-9b`), checkout limpo; perfil com sha256 `4918716b…` |
| Reversão preparada, não usada | `d69aa90d6a30ccde2ff9c4bc737aed081644b542` |
| `main` no GitHub | `5b190bc` → `fc3c4bf` por **fast-forward** (`git push origin fc3c4bf:refs/heads/main`), sem force-push, reset nem rebase. Coincide com a produção |

Os dois commits foram buscados e conferidos antes da parada (`preparacao.json`): presentes localmente, pai, branch e só o perfil alterado. O hash do perfil da reversão é igual ao original. Só o commit de aplicação revisado foi usado.

## 3. Revisão carregada e configuração do vLLM

**Revisão comprovadamente carregada:** `b7b02b9b0e128b5961be3226ce85d71cd52a94a7`.
- O engine registrou `revision=b7b02b9b…, tokenizer_revision=b7b02b9b…`.
- A prova é `comprovada: true`, pela fonte `args_revision`.
- `/v1/models` mostrou `RedHatAI/Qwen3.5-9B-FP8-dynamic`.
- O `refs/main` do cache continua em `b7b02b9b`.

Com isso, a incerteza histórica sobre a revisão original fica resolvida daqui em diante: a produção agora declara e carrega a revisão por hash. A carga anterior, de 16/12 a 21/12, continua não comprovada, como registrado.

**Argumentos efetivos** (linha `non-default args` da execução nova):
- `model` e `model_tag`: `RedHatAI/Qwen3.5-9B-FP8-dynamic`;
- `revision`: `b7b02b9b0e128b5961be3226ce85d71cd52a94a7`;
- `host` 127.0.0.1, `port` 8101;
- `max_model_len` 8192, `max_num_seqs` 8, `max_num_batched_tokens` 2048;
- `gpu_memory_utilization` 0.45, `prefix_match_unit` 16;
- `enable_auto_tool_choice` true, `tool_call_parser` `qwen3_coder`;
- `limit_mm_per_prompt`: image 4 de 512×512, video 0;
- `mm_processor_kwargs`: size, longest_edge 262144;
- `mm_processor_cache_gb` 1.0.

**Diferença para o registro original:** só `revision`. Continuam iguais o modelo, a quantização, o tokenizer, o nome servido, os parâmetros de inferência e as dependências.

## 4. Medições

| Etapa | Medido | Limite |
| --- | --- | --- |
| Parada do vLLM anterior (PID 3001724) | 0,5 s | 100 s |
| Subida até o `/health` | 50,6 s | 120 s (fase de 170 s; folga final de 118,7 s) |
| Sem LLM (`producao_parada` 23:41:24 → `producao_restaurada` 23:42:16 UTC) | **52 s (0,87 min)** | meta de 10 min |
| Espera do painel, com o LLM no ar | 23:42:23 → 23:50:38 UTC | 15 min |

**Orçamento** (`orcamento.json`, com as duas tentativas somadas): 3,0 min usados, saldo de 267,0 min. Os ciclos A e B cabem com a reserva de 45 min.

**VRAM na 5090** (MiB; tolerância de ±5%):

| | Original | P4 validada | Fim (depois do uso) |
| --- | --- | --- | --- |
| `pegasus-llm` | 14830 | 14718 (−0,8%) | 15076 |
| `pegasus-api` | 2402 | 2402 | 2434 |
| Cache KV (tokens) | 15.701 | 15.701 | — |

**Unidades:**
- `pegasus-api` (MainPID 2934072) e `pegasus-busca` (2816844) mantiveram o mesmo processo e a mesma execução.
- `pegasus-llm`: 3001724 → 3004036.
- `NRestarts=0` nas três.
- Ninguém usou `pegasus-ligar` nem `pegasus-status`.

## 5. Painel orçamentário

O coordenador autorizou só a execução temporária da demonstração local do IFG em Dados – PROAD no Mac, porque a caixa de perguntas, que é o que usa o LLM, existe apenas na demonstração. O executor fez a consulta pedida, sem alterar nada do painel:

| | |
| --- | --- |
| Pergunta | "Qual campus teve o maior percentual de execução em 2025?" |
| Resposta (HTTP 200, `POST /api/demonstracao/perguntas`, 23:50:21–22 UTC) | "O campus Senador Canedo teve o maior percentual de execução em 2025, com 93,8%." `origemDoTexto: modelo`, consulta `comparar_campus` (exercício 2025). É o valor esperado pelo roteiro da demonstração |
| No vLLM da produção | `POST /v1/chat/completions` às 23:50:22 UTC (dois pedidos, HTTP 200), atendidos pelo PID **3004036**, a execução da P4 com `revision=tokenizer_revision=b7b02b9b…`. O aquecimento da API usa outros endpoints (`/tokenize`, `/v1/completions`) |

Registro: `painel_p4.json` (23:50:38 UTC) e `P4b/demonstracao_painel/` (`consulta.txt` e `vllm_log.txt`).

**Encerramento da demonstração:**
- o Django parou;
- o encaminhamento da porta 8011 foi cancelado;
- o Postgres da demonstração parou, e o Docker Desktop, que estava fechado antes, foi fechado de novo;
- nenhum arquivo do projeto do painel foi alterado (`git status` limpo);
- a conexão SSH mestre que já existia no Mac foi preservada.

## 6. Conferência dos serviços reais e do journal

Os serviços reais foram conferidos além do código de saída: `estado.json` (`coerente: true`) e a conferência independente `conferencia_final_erros.json`, às 23:50:4x UTC, depois dos testes funcionais e do painel. A conferência leu o journal **desde o cursor do registro original**:
- **API:** 2 linhas novas. A queda das 23:41:31 foi tolerada (mensagem exata, mesma execução e PID, dentro da interrupção, única, com a volta às 23:42:15). A outra é a própria volta. Nenhuma linha ficou em `nao_tolerados`.
- **vLLM:** **nenhuma** linha `ERROR`/`Traceback`/`CRITICAL` nova, nem na execução encerrada nem na atual. Desta vez, a parada **não** gerou `EngineDeadError`. Como não houve linha, nada foi classificado como não bloqueante e não houve o que verificar uma a uma.
- **Estado:** as três unidades `active`, checkout `fc3c4bf`, engine `b7b02b9b/b7b02b9b`, exclusividade LIVRE, `/status` com o LLM disponível e 0 tablets.

## 7. Exclusividade e SciTech Ear

- **Consultas:** 122 em modo `restauracao`, de 23:41:24 a 23:50:42 UTC, **todas LIVRE**. Foram feitas:
  - antes da manutenção, antes de parar e antes de subir;
  - em 11 consultas da espera do `/health` e logo depois da subida;
  - na espera da API e antes de cada teste funcional e depois deles;
  - em 101 consultas da espera do painel.
- **GPU 5090:** só o `pegasus-llm` e a `pegasus-api`. Nenhuma contenção foi necessária.
- **SciTech Ear:** só as verificações passivas autorizadas (`systemctl is-active` e `nvidia-smi`, dentro da exclusividade). Nada foi alterado, reiniciado ou consultado.

## 8. Desvios, limitações e riscos residuais

**Desvios:**
- O painel foi testado pelo executor na demonstração local, não pelo coordenador no iPad. A caixa de perguntas não existe no painel publicado (o Django a recusa fora da demonstração). A mudança foi autorizada expressamente.
- Para a demonstração, o Docker Desktop foi aberto e depois fechado.
- O `ssh -L` foi multiplexado na conexão mestre existente: o encaminhamento ficou nela e foi cancelado com `ssh -O cancel`. A conexão mestre não foi derrubada.
- O primeiro sinal de término não encerrou o processo do servidor de desenvolvimento do Django, e foi preciso um segundo. Ele era do próprio executor.

**Limitações:**
- O painel publicado (`numbers.ifg.edu.br/ifg-em-dados-proad`) não usa o LLM e não foi testado, porque não depende desta manutenção.
- A conferência da caixa de perguntas cobre uma pergunta.

**Riscos residuais:**
- **Cache local:** a produção agora depende do snapshot `b7b02b9b` no cache local (com o modo offline). Se esse snapshot faltar, a subida falha em vez de carregar outro silenciosamente. Esse é o comportamento desejado, mas exige não apagar o cache.
- **Memória depois do uso:** a VRAM do vLLM subiu para 15076 MiB (+1,7% sobre o original) com o uso. É o crescimento normal com o cache de multimodal e de prefixos, e continua dentro da fração de 0,45.

## 9. Recomendação sobre o Checkpoint B

A condição da P4 para o Checkpoint B está cumprida: a revisão está fixada e comprovada na produção, a `main` coincide com a produção e o orçamento tem 267 min de saldo. Recomendo submeter ao auditor a liberação do ciclo A. **Nada foi iniciado:** ciclos A e B, benchmarks e downloads aguardam nova autorização.
