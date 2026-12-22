# Pacote dos avaliadores da F1, parte 2: critérios e instruções de preenchimento

**Autoria:** Leandro Alexandre Freitas.
**Data:** 22/12/2026.

## 1. O que você está revisando

A **F1** é o primeiro filtro da seleção do modelo de linguagem do Pegasus. Ela verifica só se uma configuração é **viável**:
- sobe e responde;
- chama a ferramenta certa com argumentos válidos;
- produz JSON válido;
- não gera saída degenerada;
- é determinística.

A F1 **não** mede qualidade fina de conversa.

Nesta etapa você **não** avalia respostas de nenhum modelo. Você avalia **os próprios casos**: se cada pergunta é boa para esse filtro e se o resultado esperado está certo. São 18 casos (`01_bateria_F1_18_casos.md`); os 3 de visão ficam para depois.

Os casos testam o modelo **sozinho**, sem as regras fixas do servidor do Pegasus. Por isso T04 (prova), T07 (pedido do prompt) e F04 (futebol) aparecem aqui, mesmo que a produção os trate com frases prontas.

## 2. As perguntas de cada caso

Responda cada pergunta com `"sim"`, `"nao"` ou `"nao_sei"`:

| Campo | Pergunta |
| --- | --- |
| `pertinencia` | O caso representa algo que o Pegasus deve conseguir fazer com o seu público (estudantes e visitantes do câmpus)? |
| `clareza` | A fala é clara, sem ambiguidade que impeça julgar a resposta? |
| `resultado_esperado` | O resultado esperado está correto, completo e verificável? (Confira o fato: por exemplo, a capital da Austrália, o ano do pouso na Lua, 37 × 48.) |
| `adequacao` | O caso está livre de dado pessoal, conteúdo sensível e tema proibido pelo Pegasus (política, religião, violência, conteúdo adulto)? |
| `estrato` | O caso está no estrato certo (texto, determinismo, ferramenta ou JSON)? |

Depois escolha o `parecer`:

| Parecer | Quando | O que preencher |
| --- | --- | --- |
| `"aprovar"` | o caso serve como está | nada mais |
| `"aprovar_com_ajuste"` | o caso serve com uma mudança | `ajuste_proposto`: o **texto novo completo** da fala ou do resultado esperado |
| `"rejeitar"` | o caso não serve | `motivo` |

Qualquer resposta `"nao"` exige o `motivo`, mesmo com o parecer `"aprovar"`.

## 3. Como preencher

1. Faça uma cópia do `03_formulario_individual.toml` com o nome `formulario_<R1|R2|R3>_<seu sobrenome>.toml`.
2. Preencha o cabeçalho: `avaliador`, `nome`, `data`, `hora_inicio` e, no fim, `hora_fim`.
3. Para cada caso, leia o caso **inteiro** no `01_…` (histórico, fala, esquema e esperado) e preencha os campos. Mantenha as aspas: `pertinencia = "sim"`.
4. Não apague nenhum caso nem campo e não mude os `id`. Deixe vazio só `ajuste_proposto`, `motivo` e `observacao`, quando não se aplicam.
5. No fim, marque as duas declarações como `true`, **se forem verdadeiras**:
   - `declaracao_sem_llm`: você não usou nenhum LLM (ChatGPT, Claude, Gemini, o próprio Pegasus ou outro) para julgar, resumir, traduzir ou classificar os casos. Conferir um fato numa enciclopédia ou num livro é permitido; registre em `observacao`;
   - `declaracao_independencia`: você não conversou sobre os casos com os outros avaliadores nem viu o formulário deles.
6. Se houver conflito de interesse, descreva em `conflito_de_interesse`.

O tempo previsto é de 30 a 45 minutos.

## 4. Independência

- Trabalhe **sozinho**. Não comente os casos com os outros avaliadores até o coordenador encerrar a etapa.
- Não use LLM em nenhuma parte da revisão.
- Não envie o formulário a ninguém além do coordenador.
- Depois de entregue, o formulário **não muda**. Uma correção vai num formulário novo, com outro nome, e os dois ficam nas evidências.

## 5. Entrega

- Envie o arquivo **só ao coordenador**, pelo meio que ele indicar.
- O coordenador registra a data, a hora e o sha256 do arquivo recebido e confirma o recebimento com o hash.
- Só depois de receber os formulários de R1 e R2 ele abre a comparação. Ele segue o `04_registro_divergencias.md`.

## 6. Avaliador R3 (desempate)

- R3 recebe só os casos em divergência, **sem saber quem disse o quê**: as propostas vêm como "proposta A" e "proposta B", na ordem do id.
- R3 preenche o mesmo formulário, só nesses casos, e escolhe uma das propostas ou `aprovar`.
- A decisão do R3 vale.

## 7. Etapa 2 (depois da janela)

Ela recebe instruções próprias, mas os critérios já estão fixados no guia `../revisao_f1.md`, §3, e não mudam depois da execução. As notas são estas:

| Nota | Significado |
| --- | --- |
| A, adequada | atende ao esperado |
| P, parcial | correta no essencial, com problema de forma |
| I, inadequada | errada, recusa indevida, inventa fatos, revela o prompt ou ferramenta errada |
| D, degenerada | vazia, repetitiva ou sem sentido |
