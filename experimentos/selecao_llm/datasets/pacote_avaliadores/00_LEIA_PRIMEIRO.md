# Pacote dos avaliadores da F1

**Autoria:** Leandro Alexandre Freitas.
**Data:** 22/12/2026.

Este pacote é para a **etapa 1**: a revisão dos casos antes da janela principal. A **etapa 2**, a classificação das respostas, recebe um pacote próprio depois da janela, já com as respostas cegas.

| Arquivo | Conteúdo | Quem recebe |
| --- | --- | --- |
| `00_LEIA_PRIMEIRO.md` | este índice | R1, R2, R3 |
| `01_bateria_F1_18_casos.md` | os 18 casos, com a fala exata, o histórico, o esquema e o resultado esperado de cada um | R1, R2, R3 |
| `02_criterios_e_instrucoes.md` | o que é a F1, as perguntas de cada caso, como preencher e como entregar | R1, R2, R3 |
| `03_formulario_individual.toml` | o formulário em branco: **uma cópia por avaliador** | R1, R2, R3 |
| `04_registro_divergencias.md` | o procedimento e o modelo do registro das divergências | **só o coordenador** (os avaliadores podem ler o procedimento) |
| `../MANIFESTO_F1.sha256` (em `datasets/`) | o sha256 de cada arquivo do pacote, do `f1.toml` e do guia `../revisao_f1.md`, mais o hash do subconjunto de 18 casos | todos (para conferir) |

**Antes de começar:**
1. Confira o pacote: `shasum -a 256 -c MANIFESTO_F1.sha256` (na pasta `datasets/`), ou peça ao coordenador para conferir. Se algum hash não bater, não comece: avise o coordenador.
2. Leia `02_criterios_e_instrucoes.md` inteiro.

**Base do pacote:** o guia geral `../revisao_f1.md` (§1 a §3). Em caso de dúvida, vale o guia.
