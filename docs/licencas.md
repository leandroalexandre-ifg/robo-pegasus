# Licenças

Modelos, vozes e bibliotecas usados pelo Robô Pegasus. Confira a licença antes de adicionar qualquer item novo e registre aqui.

## Modelos

| Item | Origem | Licença | Observações |
| --- | --- | --- | --- |
| Whisper large-v3-turbo | [openai/whisper-large-v3-turbo](https://huggingface.co/openai/whisper-large-v3-turbo) | MIT | Pesos originais da OpenAI. |
| Whisper large-v3-turbo (CTranslate2) | [mobiuslabsgmbh/faster-whisper-large-v3-turbo](https://huggingface.co/mobiuslabsgmbh/faster-whisper-large-v3-turbo) | MIT | Conversão usada pelo faster-whisper, em `modelos/hub`. |
| Whisper large-v3 (CTranslate2) | [Systran/faster-whisper-large-v3](https://huggingface.co/Systran/faster-whisper-large-v3) | MIT | Só em experimento (`scripts/experimento_stt.py`), em `modelos/hub`; pesos originais da OpenAI (MIT). |
| Silero VAD v6 (ONNX) | [snakers4/silero-vad](https://github.com/snakers4/silero-vad) | MIT | Arquivo `silero_vad_v6.onnx` que vem dentro do pacote faster-whisper (`faster_whisper/assets/`); usado em fluxo, na CPU, pelo onnxruntime. |
| Qwen3.8 27B | [Qwen/Qwen3.8-27B](https://huggingface.co/Qwen/Qwen3.8-27B) | Apache-2.0 | Modelo base. |
| Qwen3.8 27B AWQ INT4 | [cyankiwi/Qwen3.8-27B-AWQ-INT4](https://huggingface.co/cyankiwi/Qwen3.8-27B-AWQ-INT4) | Apache-2.0 | Quantização servida pelo vLLM. |
| Qwen3.5 9B | [Qwen/Qwen3.5-9B](https://huggingface.co/Qwen/Qwen3.5-9B) | Apache-2.0 | Modelo base (candidato a substituir o 27B). |
| Qwen3.5 9B FP8 | [RedHatAI/Qwen3.5-9B-FP8-dynamic](https://huggingface.co/RedHatAI/Qwen3.5-9B-FP8-dynamic) | Apache-2.0 | FP8 dinâmico (compressed-tensors), revisão `790f057`. O Qwen não publica FP8 oficial do 9B. |
| paraphrase-multilingual-MiniLM-L12-v2 | [sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2](https://huggingface.co/sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2) | Apache-2.0 | Embeddings do classificador por sentido (`pipeline/sentido.py`), na CPU, em `modelos/hub`. 118 M parâmetros, ~460 MB de RAM, ~5 ms por fala. Alternativa medida: [intfloat/multilingual-e5-small](https://huggingface.co/intfloat/multilingual-e5-small) (MIT), mesmo tamanho e tempo. |

## Vozes

| Item | Origem | Licença | Observações |
| --- | --- | --- | --- |
| Piper `pt_BR-faber-medium` | [rhasspy/piper-voices](https://huggingface.co/rhasspy/piper-voices/tree/main/pt/pt_BR/faber/medium) | Dataset CC0 | Ajustada a partir do modelo base `hifi_tts_92` (Hi-Fi TTS, leitora 92, conjunto de dados sob CC BY 4.0). Em `modelos/piper`. |

## Bibliotecas do servidor

| Item | Versão | Licença | Observações |
| --- | --- | --- | --- |
| faster-whisper | 1.2.1 | MIT | |
| noisereduce | 3.0.3 | MIT | Só em experimento (grupo `experimentos` do `pyproject.toml`): redução de ruído antes do Whisper. Traz scipy (BSD-3-Clause), matplotlib (PSF/compatível com BSD) e joblib (BSD-3-Clause). |
| CTranslate2 | 4.9.0 | MIT | |
| nvidia-cublas-cu12 | 12.9.3.13 | Licença NVIDIA (redistribuível) | cuBLAS 12 exigido pelo CTranslate2. |
| piper-tts | 1.8.0 | **GPL-3.0-or-later** | Importado como biblioteca. Sem efeito enquanto o servidor for de uso interno; se o código do servidor for distribuído, rever (ou chamar o Piper como subprocesso). |
| onnxruntime | 1.31.1 | MIT | Usado pelo Piper. |
| vLLM | 0.33.0 | Apache-2.0 | |
| transformers | 5.20.2 | Apache-2.0 | Já vinha com o vLLM; carrega o modelo do classificador por sentido (sem `sentence-transformers`). |
| openai (SDK Python) | 3.49.0 | Apache-2.0 | Cliente da API do vLLM. |
| PyTorch | 2.14.0 | BSD-3-Clause | |
| httpx | 0.28.1 | BSD-3-Clause | Cliente HTTP das ferramentas; já vinha como dependência do SDK openai. |
| Pillow | 13.0.0 | MIT-CMU (HPND) | Visão sob demanda: reduz as fotos do tablet a 512 px e tira os metadados. Já vinha com o vLLM. |

## Serviços e dados externos (ferramentas do LLM)

| Item | Origem | Licença / termos | Observações |
| --- | --- | --- | --- |
| SearXNG | [searxng/searxng](https://github.com/searxng/searxng), imagem Docker `searxng/searxng:2026.11.9-57ff753ad` (fixada pelo digest em `servidor/systemd/pegasus-busca.service`) | **AGPL-3.0-or-later** | Roda sem modificação, como serviço separado, só em 127.0.0.1; o servidor só faz pedidos HTTP a ele. Se o SearXNG for modificado e oferecido pela rede, o código modificado precisa ser publicado. Configuração em `servidor/searxng/settings.yml`. |
| Open-Meteo (API de previsão e de geocodificação) | [open-meteo.com](https://open-meteo.com/) | Dados CC BY 4.0; API gratuita para uso não comercial (até 10 mil pedidos/dia) | Sem chave. O robô não cita fontes em voz (decisão do projeto, 2026-12-02); a atribuição CC BY 4.0 ("dados de Open-Meteo.com") fica nesta tabela e na documentação. Uso comercial exige plano pago. |
| Wikidata (API wbsearchentities, wbgetclaims e wbgetentities) | [www.wikidata.org](https://www.wikidata.org/w/api.php) | Dados CC0 1.0 (domínio público) | Só para perguntas de cargo (quem ocupa agora): o servidor lê o chefe de governo (P6) ou de Estado (P35) e monta a frase. Sem chave; mesmo User-Agent da Wikipédia. |
| Wikipédia em português (API MediaWiki) | [pt.wikipedia.org](https://pt.wikipedia.org/w/api.php) | Textos CC BY-SA 4.0 | Também o campo `prefeito`/`governador` da caixa de informações (só o nome, um fato). O robô não cita fontes em voz (decisão do projeto, 2026-12-02): diz só fatos curtos, sem reproduzir o texto do verbete; a atribuição fica nesta tabela e na documentação. User-Agent `RoboPegasus/0.1 (+URL do repositório)`, como pede a política da Wikimedia. |
| Buscadores consultados pelo SearXNG | DuckDuckGo, Brave, Bing, Wikipedia | Termos de cada serviço | Trechos curtos (até 3 resultados) usados só para a resposta falada, sem guardar. Limite de 20 buscas/min para não sobrecarregar. |
| Portal da Transparência do Governo Federal (API de dados) | [api.portaldatransparencia.gov.br](https://api.portaldatransparencia.gov.br/swagger-ui/index.html) | Dados públicos (Lei de Acesso à Informação, Lei 12.527/2011) | Fora da conversa: `scripts/coletar_transparencia.py` baixa a despesa executada da UG (documentos de empenho, liquidação e pagamento) para um SQLite local, sem dados pessoais. Chave gratuita (cadastro com conta gov.br) em `PEGASUS_TRANSPARENCIA_CHAVE`, no `pegasus.env`; 60 requisições/min por padrão. Mesmo User-Agent das outras ferramentas. |
| Páginas do IFG (portal www.ifg.edu.br: Câmpus Inhumas, calendário acadêmico, Estude no IFG) | [ifg.edu.br](https://www.ifg.edu.br/inhumas) | Conteúdo institucional público, sem licença aberta declarada | Coletor da base de conhecimento (`scripts/coletar_conhecimento.py`): respeita o robots.txt, 1 requisição por segundo, User-Agent do projeto; o texto bruto fica no servidor (`bruto/`, fora do Git) e só fatos curtos reescritos, revisados por pessoa, com a URL de origem, vão à base. O portal tem proteção contra robôs (Radware): o coletor para a fonte quando ela aparece e não a contorna. |
| Site do núcleo NumbERS (Programa S.T.A.R.T.) | [numbers.ifg.edu.br](https://numbers.ifg.edu.br/) | Conteúdo do próprio núcleo | Mesmo coletor e regras; o site é uma SPA (texto só com JavaScript, pelo Playwright, se instalado); a página `/api/public/v1/start` é estática e liberada no robots.txt. |

## Bibliotecas do app

| Item | Versão | Licença | Observações |
| --- | --- | --- | --- |
| Flutter | 3.44.4 | BSD-3-Clause | Dart 3.12.2. |
| web_socket_channel | 3.0.3 | BSD-3-Clause | Cliente WebSocket. |
| record | 7.2.0 | BSD-3-Clause | Captura do microfone em PCM 16 kHz. |
| flutter_pcm_sound | 3.3.3 | Unlicense | Reprodução do PCM da resposta em fluxo. |
| camera | 0.12.2 | BSD-3-Clause | Visão sob demanda: câmera frontal ligada só quando o servidor pede fotos (`camera_android_camerax` 0.7.6, também BSD-3-Clause). |
| wakelock_plus | 1.8.2 | BSD-3-Clause | Tela sempre ligada. |
| shared_preferences | 2.5.6 | BSD-3-Clause | Guarda o endereço do servidor e o token. |
| path_provider | 2.1.6 | BSD-3-Clause | Pasta do app para as gravações de teste (só no tablet). |
