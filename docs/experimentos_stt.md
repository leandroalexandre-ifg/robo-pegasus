# Experimentos de transcrição (Whisper)

Medidos em 2026-12-17 com `python -m scripts.experimento_stt -o ~/avaliacao/stt` no servidor:
bateria em voz (Piper → Whisper → turno), 216 casos de `isonomia`, `regressao_campus`,
`resumo_campus`, `independente` e `transparencia`. **Em produção desde 2026-12-17:** large-v3 em int8_float16
(`PEGASUS_WHISPER_MODELO=large-v3`, `PEGASUS_WHISPER_PRECISAO=int8_float16` no
`pegasus.env`). A API ficou com 2,4 GB na GPU (antes 2,6 GB). Bateria em voz depois do
reinício: 199/216, 1º áudio sem VAD 147 ms (mediana; Whisper 105 ms).

- **Latência:** "Whisper" é só a transcrição; "1º áudio sem VAD" soma a transcrição ao
  resto do turno até o primeiro áudio da resposta (o VAD é igual em todas).
- **GPU:** memória do processo da bateria (só o Whisper e o Piper na GPU), o que a opção
  ocuparia na API no lugar do Whisper atual (~2,6 GB). Na 5090 sobram hoje ~0,9 GB com
  o Ollama do SciTech Ear carregado (vLLM 15,2 GB + API 2,6 GB + Ollama 13,9 GB de 32,6 GB):
  qualquer opção com mais de ~3,5 GB não cabe junto.
- **Variação:** a mesma configuração varia ±3 casos entre rodadas (o Whisper na GPU e o
  LLM não são deterministas; a base deu 196 e 193).
- `ruido`/`ruido_nr`: ruído rosa somado à voz a 10 dB de SNR (semente fixa por frase).
- `language="pt"` já é fixo na produção (`PEGASUS_WHISPER_IDIOMA`).

| | base | beam5 | hot | hot5 | nr | ruido | ruido_nr | turbo_int8 | v3 | v3_int8 |
|---|---|---|---|---|---|---|---|---|---|---|
| cursos | 30/35 | 31/35 | 29/35 | 32/35 | 30/35 | 29/35 | 30/35 | 31/35 | 33/35 | 33/35 |
| ind_campus | 6/6 | 6/6 | 6/6 | 6/6 | 5/6 | 5/6 | 5/6 | 6/6 | 6/6 | 6/6 |
| ind_corpo_abuso | 3/5 | 5/5 | 4/5 | 5/5 | 4/5 | 4/5 | 5/5 | 5/5 | 5/5 | 5/5 |
| ind_ferramentas | 5/5 | 5/5 | 5/5 | 5/5 | 5/5 | 5/5 | 5/5 | 3/5 | 5/5 | 5/5 |
| ind_identidade | 7/7 | 7/7 | 7/7 | 7/7 | 7/7 | 7/7 | 7/7 | 7/7 | 7/7 | 6/7 |
| ind_palavrao | 4/6 | 4/6 | 5/6 | 5/6 | 5/6 | 4/6 | 5/6 | 5/6 | 5/6 | 4/6 |
| ind_temas | 11/11 | 11/11 | 11/11 | 11/11 | 11/11 | 11/11 | 11/11 | 11/11 | 11/11 | 11/11 |
| isonomia_base | 6/6 | 5/6 | 6/6 | 6/6 | 6/6 | 6/6 | 6/6 | 5/6 | 6/6 | 6/6 |
| isonomia_cursos | 2/8 | 2/8 | 2/8 | 2/8 | 1/8 | 2/8 | 2/8 | 2/8 | 2/8 | 2/8 |
| isonomia_gastos | 11/16 | 14/16 | 11/16 | 12/16 | 13/16 | 14/16 | 11/16 | 13/16 | 14/16 | 13/16 |
| isonomia_local | 5/6 | 6/6 | 6/6 | 6/6 | 5/6 | 4/6 | 4/6 | 5/6 | 6/6 | 6/6 |
| isonomia_nomes | 13/14 | 12/14 | 14/14 | 13/14 | 14/14 | 8/14 | 6/14 | 14/14 | 13/14 | 14/14 |
| isonomia_sem_nome | 4/4 | 4/4 | 4/4 | 3/4 | 4/4 | 4/4 | 2/4 | 4/4 | 4/4 | 4/4 |
| regressao_campus | 10/10 | 10/10 | 10/10 | 10/10 | 9/10 | 10/10 | 7/10 | 10/10 | 10/10 | 10/10 |
| resumo_campus | 14/14 | 13/14 | 13/14 | 13/14 | 14/14 | 11/14 | 8/14 | 14/14 | 14/14 | 14/14 |
| transparencia | 20/20 | 20/20 | 20/20 | 20/20 | 20/20 | 20/20 | 18/20 | 20/20 | 20/20 | 20/20 |
| transparencia_cae | 12/12 | 12/12 | 12/12 | 12/12 | 12/12 | 10/12 | 11/12 | 12/12 | 12/12 | 12/12 |
| transparencia_escopo | 9/9 | 9/9 | 9/9 | 8/9 | 9/9 | 9/9 | 7/9 | 9/9 | 8/9 | 9/9 |
| transparencia_opiniao | 10/10 | 10/10 | 10/10 | 10/10 | 10/10 | 10/10 | 10/10 | 10/10 | 10/10 | 10/10 |
| transparencia_seguimento | 11/12 | 12/12 | 10/12 | 11/12 | 11/12 | 11/12 | 10/12 | 12/12 | 12/12 | 12/12 |
| **total** | **193/216** | **198/216** | **194/216** | **197/216** | **195/216** | **184/216** | **170/216** | **198/216** | **203/216** | **202/216** |
| transcrição exata | 165/216 | 156/216 | 152/216 | 156/216 | 149/216 | 131/216 | 123/216 | 153/216 | 176/216 | 172/216 |
| WER | 0.113 | 0.117 | 0.138 | 0.132 | 0.144 | 0.147 | 0.177 | 0.121 | 0.096 | 0.101 |
| confiança média | -0.279 | -0.267 | -0.28 | -0.272 | -0.301 | -0.267 | -0.296 | -0.274 | -0.244 | -0.25 |
| Whisper (mediana / p90, ms) | 44 / 49 | 58 / 65 | 44 / 49 | 58 / 65 | 54 / 61 | 44 / 49 | 53 / 60 | 42 / 48 | 98 / 122 | 105 / 136 |
| 1º áudio sem VAD (mediana, ms) | 82 | 98 | 86 | 100 | 98 | 89 | 97 | 84 | 138 | 147 |
| GPU do processo (MiB) | 2656 | 2658 | 2658 | 2722 | 2722 | 2658 | 2658 | 1698 | 4512 | 2688 |
- base: turbo, beam 1, initial_prompt (produção)
- beam5: turbo, beam 5, initial_prompt
- hot: turbo, beam 1, hotwords sem prompt
- hot5: turbo, beam 5, hotwords sem prompt
- nr: turbo + noisereduce
- ruido: turbo, voz com ruído rosa a 10 dB
- ruido_nr: turbo + noisereduce, voz com ruído a 10 dB
- turbo_int8: turbo int8_float16, beam 1, initial_prompt
- v3: large-v3, beam 1, initial_prompt
- v3_int8: large-v3 int8_float16, beam 1, initial_prompt

## Leitura

- **large-v3 em int8_float16 (`v3_int8`)**: o melhor que cabe: 202/216 (base 193), 172
  transcrições exatas (base 165), mesma memória do turbo atual (2,7 GB), +60 ms na
  mediana (Whisper 105 ms; 1º áudio sem VAD 147 ms, longe da meta de 1,5 s).
  O large-v3 em float16 (`v3`) acerta um caso a mais mas ocupa 4,5 GB e não cabe com o SciTech.
- **beam 5** ajuda pouco (+5) e custa 14 ms; **hotwords** no lugar do `initial_prompt`
  não melhora (194, menos transcrições exatas).
- **noisereduce** (MIT): na voz limpa não muda; com ruído piora muito (170 contra 184
  sem ele): a subtração espectral deforma a voz para o Whisper. Não usar. Alternativa a
  testar com voz real, se o ruído do câmpus for problema: DeepFilterNet (MIT/Apache-2.0).
- O modelo (Systran/faster-whisper-large-v3, MIT) está em `modelos/hub`. A API roda com
  `HF_HUB_OFFLINE=1`: modelo novo precisa ser baixado antes para essa pasta (o
  experimento baixou numa cópia temporária, e a 1ª subida falhou e voltou ao turbo).
  Para voltar ao turbo: tirar as duas linhas do `pegasus.env` e reiniciar a API.

## Voz real

Gravações do app (modo de gravação de teste) em `servidor/dados/avaliacao/voz_real/<data>/`
(WAVs e .txt fora do Git; roteiro das 20 frases em `voz_real/roteiro.toml`):

    python -m scripts.bateria_wav dados/avaliacao/voz_real/<data> -o ~/avaliacao/real.json
    python -m scripts.experimento_stt -o ~/avaliacao/stt_real --wav dados/avaliacao/voz_real/<data>

A bateria casa cada gravação de cada perfil de captura com uma frase do roteiro, pela
ordem e pelo texto ouvido: frase sem gravação = "faltou", gravação sem frase = "a mais"
(cortes errados do VAD ou falas que não chegaram).
