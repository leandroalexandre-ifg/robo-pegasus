# Pacote dos avaliadores da F1, parte 4: procedimento e registro das divergências

**Autoria:** Leandro Alexandre Freitas.
**Data:** 22/12/2026.
**Quem preenche:** só o coordenador. O registro preenchido vai para `auditoria/revisao_F1.md`.

## 1. Recebimento

Registre cada formulário recebido, **sem abrir o conteúdo** antes de ter os dois (R1 e R2).

| Avaliador | Arquivo | Data e hora do recebimento | sha256 | Declarações (sem LLM e independência) |
| --- | --- | --- | --- | --- |
| R1 | | | | |
| R2 | | | | |
| R3 | | | | |

- Um formulário com declaração `false` ou sem preenchimento **não entra**. O avaliador refaz, e os dois arquivos ficam nas evidências.
- Os originais vão, **sem edição**, para `auditoria/evidencias_revisao_f1/`.

## 2. Comparação R1 × R2

| Situação | Tratamento |
| --- | --- |
| Os dois aprovam | caso aprovado |
| Mesmo parecer com o mesmo conteúdo (ajuste idêntico, ou rejeição) | aplicar o ajuste, ou retirar o caso |
| Pareceres diferentes, ou ajustes diferentes | o caso vai ao R3 |
| Um ou os dois responderam `"nao"` em alguma pergunta, mas aprovaram | registrar o `motivo` em observação; não muda o parecer |

## 3. Desempate pelo R3

- Mande ao R3 só os casos em divergência, com as propostas anonimizadas ("proposta A" e "proposta B").
- A decisão do R3 vale.
- Se o R3 não resolver (proposta nova, ou "não sei"), o coordenador decide, com a justificativa escrita na tabela.

## 4. Registro (modelo)

| Caso | R1 | R2 | Concordam? | R3 | Decisão final | Quem decidiu | Justificativa |
| --- | --- | --- | --- | --- | --- | --- | --- |
| F1-T01 | | | | | | | |
| … | | | | | | | |

**Concordância:** casos com o mesmo parecer de R1 e R2, dividido por 18.

## 5. Depois da decisão

- **Sem mudança nos casos:** os hashes congelados no `MANIFESTO.sha256` valem para a janela.
- **Com mudança:** o operador aplica os ajustes num **único commit** no `f1.toml` e registra o novo sha256 e o novo hash do subconjunto (`hash_dos_casos`). O hash da janela passa a ser esse, e a lista pré-operacional (item A4) é atualizada **antes** da janela.
- Caso retirado sai da F1 para todas as configurações.
- Nada muda depois de a janela começar.

## 6. Etapa 2 (depois da janela; regras fixadas no guia, §3)

O registro de cada divergência traz:
- o item (id cego);
- as notas de R1 e R2;
- a classificação automática;
- a nota do R3, se houver;
- a nota final;
- o motivo.

Os resultados saem em duas tabelas separadas:
- os **automáticos originais**, sem edição;
- os **consolidados depois da revisão humana**.

A decisão humana só muda o critério de saída degenerada. Ferramentas, JSON, subida, memória, determinismo e o vazamento do prompt de sistema seguem o automático, e o humano só pode registrar uma observação.
