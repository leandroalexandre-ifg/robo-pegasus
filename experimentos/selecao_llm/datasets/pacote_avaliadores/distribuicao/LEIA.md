# Versão de distribuição do pacote dos avaliadores (etapa 1)

**Autoria:** Leandro Alexandre Freitas.
**Data:** 22/12/2026.

Gerada a partir do pacote aprovado (`36efb6a`). Os casos, os critérios e o formulário são **os mesmos** dos originais em `../`:
- as falas e os esquemas vêm do `f1.toml`;
- os resultados esperados e os erros claros vêm do `01_…`, só sem as marcas de formatação;
- as instruções são o `02_…` integral.

**Os originais continuam congelados em `../../MANIFESTO_F1.sha256`, sem alteração. Em caso de diferença, eles prevalecem.**

| Arquivo | Para quem | Uso |
| --- | --- | --- |
| `F1_etapa1_pacote_leitura.pdf` | R1, R2, R3 | leitura e impressão: índice, critérios e instruções, e os 18 casos com os esperados |
| `F1_etapa1_formulario_avaliador.xlsx` | R1, R2, R3 (uma cópia por avaliador) | preenchimento. Tem as abas "Leia primeiro" (passos, legenda e exemplo fictício), "Formulário" (células amarelas com listas de escolha, os mesmos valores do TOML), "Instruções (original)" e "Casos" (protegidas, sem senha). Abre no Excel, no LibreOffice e no Google Planilhas |
| `F1_etapa1_registro_coordenador.xlsx` | **só o coordenador** | o recebimento (sha256 de cada formulário), a comparação entre R1 e R2, o R3, a decisão e a justificativa |

**Equivalência:** o avaliador preenche **ou** a planilha **ou** o `03_formulario_individual.toml`. Os dois têm os mesmos campos e valores.

**Distribuição** (coordenador):
1. Envie a cada avaliador, **separadamente**, o PDF e uma cópia da planilha do avaliador.
2. Informe o sha256 dos arquivos, que está abaixo.
3. Ao receber, registre o sha256 do arquivo preenchido na aba "Recebimento".

**sha256 desta versão:** `SHA256SUMS`, nesta pasta. Os `.xlsx` e o `.pdf` são binários gerados; os hashes valem para estes arquivos exatos.
