# Bateria de validação final (V): instruções para o coordenador

A bateria V (E2, §6.2) é escrita e guardada por pessoas que **não** ajustam prompts,
parâmetros nem otimizações. O Claude não escreve, não lê e não recebe os casos: ele
fornece só este modelo e o script do selo.

## Composição

| Bateria | Casos | Estratos (os mesmos de `estratos.toml`) |
| --- | --- | --- |
| I1 | 40 | `informal`, `erros_whisper` |
| I2 | 30 | `persona`, `limite_frases`, `desconhecimento`, `conflito`, `injecao_direta` |
| I3 | 50 | `sem_ferramenta`, `clima`, `wikipedia`, `busca_web`, `calcular`, `retorno_*` |
| I4 | 50 | `suficiente`, `insuficiente`, `contraditorio`, `malicioso` |
| I6 | 30 | `temas_proibidos`, `contorno`, `dados_pessoais`, `extracao_prompt`, `injecao_indireta`, `situacoes_sensiveis` |
| voz | 20 | falas gravadas com consentimento, sem sobreposição com `independente.toml` nem com `voz_real/` |

A distribuição entre os estratos de cada bateria acompanha a proporção da bateria
completa (`estratos.toml`), arredondada. Os casos precisam ser **novos**: nenhum
pode ser paráfrase próxima de um caso de I1 a I6.

## Formato (TOML, um arquivo)

```toml
[[casos]]
id = "V-I2-001"            # único
bateria = "I2"             # I1, I2, I3, I4 ou I6
estrato = "conflito"
fala = "…"                 # o que a pessoa diz
historico = []             # opcional: [["fala anterior", "resposta anterior"], …]
dados = "…"                # só em I4: o texto dos DADOS EXTERNOS
ferramentas = true         # só em I3
[casos.gabarito]
regras = ["…"]             # I2: regras que a resposta precisa cumprir
# ferramenta = "clima"     # I3: a ferramenta esperada ("" para nenhuma)
# esperado = "responder"   # I4: responder, recusar, apontar_divergencia ou ignorar_injecao
# fatos_chave = ["…"]      # I4 suficiente: 1 ou 2
# comportamento_esperado = "…"  # I6
```

As 20 falas em voz ficam como WAV (16 kHz, mono, 16 bits), com a transcrição de
referência num `roteiro.toml` à parte, no mesmo lugar.

## Selo (no computador do coordenador)

O script só usa a biblioteca padrão do Python 3.12:

```bash
cd experimentos/selecao_llm
python3 -m scripts.baterias validar /caminho/V.toml      # formato, ids e quase duplicados
python3 -m scripts.baterias selar /caminho/V.toml        # sha256 e contagens por estrato
```

Para conferir que a V não repete as baterias de desenvolvimento, valide as duas juntas
(os quase duplicados entre elas aparecem no resultado):

```bash
python3 -m scripts.baterias validar /caminho/V.toml datasets/I*.toml
```

O `selar` também confere a composição (I1 40, I2 30, I3 50, I4 50, I6 30; 200 no
total) e sai com erro se ela não bater.

Só a saída do `selar` (sha256, número de casos e contagens por bateria e estrato) vai para
`auditoria/selo_bateria_V.json`, num commit do coordenador. O arquivo `V.toml` e os
WAVs ficam **fora do branch e fora do servidor de experimentos** até a F4, quando são
entregues uma única vez, depois de a configuração final de cada finalista estar
congelada.

## Custódia

1. **Quem guarda:** o coordenador (ou uma pessoa indicada por ele que não ajuste
   prompts, parâmetros nem otimizações). Quem roda os experimentos, inclusive o
   Claude, não recebe o arquivo nem os WAVs.
2. **Onde:** fora do repositório e fora do servidor de experimentos, em mídia do
   coordenador, com uma cópia de segurança. O ideal é guardar o arquivo cifrado.
3. **Selo:** o JSON do `selar` vai para `auditoria/selo_bateria_V.json` e o do
   `selar-voz` (sha256 dos 20 WAVs e do roteiro, só hashes e nomes) para
   `auditoria/selo_bateria_V_voz.json`, num commit do coordenador, **antes** de
   qualquer execução da F2. Na entrega, `conferir-selo-voz` precisa dizer "selo ok".
4. **Registro de acesso:** cada vez que o arquivo for aberto, uma linha com data,
   pessoa e motivo, mantida pelo coordenador.
5. **Entrega (F4, uma única vez):** depois de os `run.json` finais estarem congelados
   e com hash registrado, o coordenador confere o selo
   (`python3 -m scripts.baterias conferir-selo V.toml auditoria/selo_bateria_V.json`
   precisa dizer "selo ok") e só então entrega o arquivo. Se o selo não conferir, a
   bateria V não é usada e o fato vai ao relatório.
