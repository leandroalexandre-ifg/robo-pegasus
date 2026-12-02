# Exemplos para o fine-tuning (LoRA) do LLM

Casos com o comportamento esperado do Pegasus, para o fine-tuning previsto depois do
piloto. As perguntas são de teste (voz sintética do Piper), não de usuários: nada aqui
vem de conversas reais, e os dados externos (clima, Wikipédia, busca) não são guardados.

## Arquivos

- `casos-2026-12-02.jsonl`: as 20 perguntas de `scripts/comparar_modelos.py --regras`
  (10 de antes e 10 das regras: conta, clima, fala emocional, piada e curiosidade),
  revisadas depois da rodada com o Qwen3.5 9B e as regras do servidor.

## Formato (uma linha JSON por caso)

| Campo | O que é |
| --- | --- |
| `id`, `regra` | identificador e a regra do servidor que vale para a fala (`app/pipeline/regras.py`) |
| `pergunta` | a fala do usuário, sem o "Ei, Pegasus" |
| `messages` | o diálogo no formato de chat da API da OpenAI; a última mensagem é o alvo: uma chamada de ferramenta (`tool_calls`) ou a fala do robô |
| `emocao` | a emoção esperada no rosto, ou `null` quando qualquer uma serve |
| `resposta_final` | a fala depois da ferramenta, quando não depende de dados externos (contas) |
| `corrigida` | `true` se a resposta foi reescrita à mão em vez de copiada do modelo |
| `observacao` | o erro que motivou o caso e onde a regra está |

O prompt de sistema e a lista de ferramentas não estão nos casos: no treino, use os
da versão em uso (`llm._prompt_da_fala`), para o exemplo bater com o que o modelo recebe.

## Como acrescentar

Rode `comparar_modelos` no servidor, leia as respostas no JSON de saída e copie para um
novo `casos-AAAA-MM-DD.jsonl` só os casos revisados. Marque `corrigida` quando reescrever.
