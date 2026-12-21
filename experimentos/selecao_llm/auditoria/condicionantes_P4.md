# Atendimento às condicionantes da autorização da P4 (antes da manutenção de 23/12)

**Autoria:** Leandro Alexandre Freitas.
**Data:** 2026-12-21. **Branch:** `experimentos/selecao-llm`, commit `2a6f598` (executor e procedimento) e o commit deste documento.
**Situação:** preparação das condicionantes concluída. A manutenção **não foi executada**. Ela acontece em 23/12/2026, às 22h, como autorizado.

## 1. Condicionantes

| # | Condicionante | Atendimento | Evidência |
| --- | --- | --- | --- |
| 2 | Só a revisão por `--revision`; modelo, nome, quantização, tokenizer, parâmetros e dependências iguais; registrar o commit completo, os hashes e a configuração carregada | A P4 (`23feeb43c8682b140b7c74b3203ec0f05eba0021`) altera só o perfil. A validação exige os argumentos do vLLM iguais aos originais, exceto `revision`. O registro guarda o commit completo, os hashes, os argumentos da execução, a linha do engine e o cache KV | `procedimento_P4.md` §1 e §5; `manutencao_p4.comparar` |
| 3.1 | Sem `pegasus-ligar`/`pegasus-status`; só as unidades necessárias; busca preservada | Só o `pegasus-llm` é reiniciado. API e busca ficam com o mesmo processo (critério `api_e_busca_preservadas`) | `test_p4_aprovada_so_reinicia_o_llm_e_espera_o_painel` |
| 3.2 | Exclusividade antes de cada subida, logo depois e durante a espera | Antes de parar, antes de subir, a cada 5 s da espera e logo depois do `/health`. Memória livre não conta. Conflito antes de parar: nada é tocado. Depois: o LLM fica parado | `test_exclusividade_antes_durante_e_depois_da_subida`, `test_conflito_*` |
| 3.3 | Limite antecipado, com o rollback dentro dos 10 min | Parada até 120 s, subida até 120 s e API até 30 s, pelos tempos reais. Rollback imediato também se o systemd reiniciar a unidade. Pior caso de 9,2 min | `procedimento_P4.md` §6; `test_subida_que_nao_responde_vai_ao_rollback_no_limite_e_valida` (a reversão começa aos 120 s), `test_reinicio_pelo_systemd_dispara_o_rollback_sem_esperar` |
| 3.4 | Rollback comparado com o registro original; desconhecido reprova; incerteza registrada | 17 verificações de estado, 4 funcionais e o painel, todas contra o registro original. `None` reprova. A nota da revisão original não comprovada vai em cada resultado | `test_validacao_reprovada_faz_rollback_e_o_registra`, `test_resultado_desconhecido_reprova` |
| 3.5 | Só os commits revisados; checkout conferido | Pai, branch e arquivo alterado conferidos antes de cada troca; `merge --ff-only <hash>`. A `main` (ainda em `05558ce`) recebe depois só o commit aplicado | `test_commit_que_nao_confere_nao_toca_a_producao` |
| 3.6 | `validar_p4 antes --sem-pedidos` com a revisão já fixada | `--revisao-esperada <commit>` | `test_3_6_linha_de_base_com_a_revisao_ja_fixada` |
| 4 | SciTech Ear | Só as verificações passivas já autorizadas (`is-active` e `nvidia-smi`, pela exclusividade). Em conflito, o Pegasus para de forma segura e o coordenador é avisado | — |

**Mudança em relação à revisão 1 do procedimento, para a ciência do auditor.** A revisão 1 parava a API junto com o LLM. Agora só o LLM é reiniciado. Motivos:
- a API não depende do perfil, porque o `PEGASUS_MODELO` não muda;
- a unidade da API só tem ordem de partida em relação ao LLM (`After=`), sem dependência;
- a API volta a ver o LLM em ~2 s;
- manter o Whisper carregado evita uma segunda subida.

Isso reduz o que é tocado (3.1). Também vale registrar que o vLLM sobe com os 2,4 GB da API já ocupados na 5090. Por isso, o cache KV e a VRAM entram na comparação.

## 2. Ensaios reais e passivos (sem reiniciar nada)

- **`manutencao_p4 registrar` contra a produção real,** só leitura, em pasta de ensaio: registro completo, sem nenhum campo vazio.
  - Checkout em `05558ce2…`, exclusividade LIVRE.
  - Engine com `revision=main` e `tokenizer_revision=main`; revisão não comprovada (a incerteza registrada).
  - Cache KV de 15.701 tokens; `NRestarts=0` nas três unidades; 0 erros nas execuções do LLM e da API.
  - VRAM de 15.196 MiB (LLM) e 2.402 MiB (API); `refs/main` do 9B em `b7b02b9b`.
  - Os argumentos do vLLM foram interpretados.
  - O registro comparado com ele mesmo passa nas 17 verificações, então o critério pode ser cumprido.
  - Evidência: `evidencias_ensaios/condicoes_p4b/registro_ensaio/`.
- **Suíte no servidor:** 313 testes passando no commit `2a6f598` (`pytest_2a6f598.txt`), ruff limpo.
- **Produção no fim:** igual. `05558ce` sem alterações; MainPIDs 2828499, 2934072 e 2816844; `NRestarts=0`; 15196 MiB e 2402 MiB.

## 3. Pendente antes de 23/12, às 22h

1. **Envio dos avisos,** até 22/12 às 22h. Faltam os endereços dos responsáveis pelos tablets e do responsável pelo painel. Sem eles, o envio fica com o coordenador, usando o texto da §6 do `verificacoes_pre_P4.md`.
2. A execução em si, em 23/12, pelos passos da §4 do `procedimento_P4.md`. Depois, o relatório final e o parecer do auditor antes de qualquer janela.
