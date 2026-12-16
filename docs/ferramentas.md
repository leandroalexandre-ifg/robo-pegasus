# Ferramentas de internet do LLM

Resumo do funcionamento em `CLAUDE.md` ("Ferramentas de internet do LLM"); código em `servidor/app/ferramentas/`.

## "custeio" no vocabulário do Whisper (2026-12-16)

Na bateria ao vivo, "quanto o câmpus gastou com custeio?" foi transcrita uma vez como "gasta o concurso". Medição como a de 2026-12-09: o mesmo áudio do Piper (447 frases das baterias, 2 sínteses cada, 894 áudios), transcrito pelo faster-whisper na CPU (int8) com os dois `initial_prompt`, e a regra conferida em cada transcrição.

| Prompt | Regra certa |
| --- | --- |
| `robô, Pegasus, IFG, Inhumas, CORAE, NumbERS, câmpus` | 838 de 894 |
| `…, câmpus, custeio` | 839 de 894 |

Uma melhora ("quem te programou?", antes ouvida como "que a gente programou.") e nenhuma piora; as outras diferenças são só de pontuação ou de palavras que não mudam a regra. As duas sínteses de "gastou com custeio" saíram certas com os dois prompts (a voz sintética não reproduz o erro da bateria ao vivo). "custeio" ficou no `WHISPER_PROMPT`. Resultado em `~/avaliacao/prompt_custeio_20261216.json` no servidor.

## Resumo do câmpus (2026-12-16)

"O que você sabe do câmpus?" tem resposta montada pelo servidor (`pipeline/resumo.py`), em até 4 frases e 16,5 s de áudio (a meta era 15 s; subiu no mesmo dia). A duração foi medida com a voz faber-medium no ritmo normal, pela bateria (`max_audio_s`, que soma o PCM de cada frase):

| Resposta | Caracteres falados | Áudio |
| --- | --- | --- |
| gasto + convite (fatos ainda pendentes) | 146 | 9,4 a 9,6 s |
| apresentação + cursos ("…como Informática.") + gasto + convite | 251 | 15,5 a 15,8 s |
| apresentação + cursos ("Tem cursos técnicos e superiores.") + gasto + convite | 233 | 14,7 a 14,9 s |
| frase aprovada ("É o câmpus do IFG em Inhumas, com cursos técnicos e superiores gratuitos, como Engenharia de Software e Química.") + gasto + convite | 261 | 16,0 a 16,3 s |

No turno, cada frase é sintetizada à parte e o Piper põe silêncio nas pontas de cada uma: sai ~16 caracteres por segundo, contra 15,5 a 18 numa frase isolada. Por isso o teto era de 240 caracteres do texto falado (15 s). Com a frase aprovada, que junta a apresentação e os cursos, o resumo com o gasto tem 261 caracteres: a meta passou a 16,5 s e o teto a 265 (`voz.para_voz`, números por extenso); passando dele, o servidor tira o fato prático, depois os cursos, depois o gasto.

Com o valor real de Inhumas ("cerca de 2 milhões 990 mil reais", por extenso mais longo que o fictício), o resumo passava de 265 caracteres e o gasto saía. Ajuste (mesmo dia): depois da apresentação, a frase do gasto não repete o nome ("Até dezembro, pagou cerca de X, sem contar salários.", 9 caracteres a menos), a apresentação e o gasto nunca saem e, faltando espaço, saem a biblioteca e depois o convite. Medição (frase aprovada + gasto + convite; a biblioteca sai nos três):

| Gasto | Caracteres | Áudio |
| --- | --- | --- |
| real: 2 milhões 990 mil, até dezembro | 260 | 16,1 a 16,2 s |
| exemplo: 27 milhões 900 mil, até novembro | 258 | 16,1 a 16,2 s |
| exemplo: 7 milhões 770 mil, até setembro | 260 | 16,6 a 16,7 s |

O teto em caracteres é uma estimativa: números por extenso ("setecentos e setenta") saem mais devagar que o resto, e o terceiro caso passa a meta por 0,1 a 0,2 s dentro do teto.

## Habilidades de resposta (2026-12-07)

Princípio: tudo o que é fixo, sensível ou factual vem do servidor; o LLM só conversa livre. Toda resposta tem no máximo 2 frases curtas (o servidor corta o resto e interrompe o LLM). Resumo das regras em `CLAUDE.md`.

- **Bateria** (`scripts/avaliar.py`, `dados/avaliacao/`): 19 categorias × 20 perguntas, com acerto (regra, texto esperado, sem termo bloqueado, até 2 frases) e latência por categoria. Rodada antes de cada item e depois dele, no servidor, com o 9B.
- **Sem fontes:** os nomes internos das fontes (`searxng`, `open-meteo`, `pt.wikipedia`, `wikidata`) ficam só no registro.
- **Segurança** (`persona/bloqueio.toml`): ordem crise > abuso > palavrão > feriado > tema > saúde > emocional. Desvios do pedido original: o relato de abuso e a crise vêm antes do palavrão (uma criança que relata violência com um palavrão precisa da frase de ajuda, não da bronca), e há uma frase de crise ("…ligue 188."), que não estava pedida. Filtro de saída: ~0,02 ms por frase (`filtro_saida` no registro). "Lula" só nas formas masculinas ("a lula" é o molusco).
- **Cargos desligados:** "quem é o prefeito de Inhumas?" é tema proibido.
- **Identidade** (`persona/identidade.toml`); "NumbERS" se lê "Nâmbers" e "CAE", "C-A-E" (`pronuncias.toml`). CORAE e CIEE ficam como o espeak lê.
- **Piadas e curiosidades:** 100 de cada, revisadas e corrigidas, mas todas com `revisado = false` até a aprovação pelo `scripts/revisar.py`.
- **Acessibilidade:** repetir, devagar (`length_scale` 1,35) e "não entendi" (fala só com hesitação ou `avg_logprob` < −1,0).
- **Clima:** cidade padrão Inhumas (`PEGASUS_CIDADE`; o `pegasus.env` do servidor ainda define outra cidade e precisa ser trocado à mão).
- **Base de conhecimento** e **encaminhamento**: ver `CLAUDE.md`. O critério de relevância é a cobertura das palavras distintivas da pergunta, não a pontuação BM25 absoluta, que fica baixa demais com poucos fatos. Primeira coleta: o portal do IFG mandou o coletor para um desafio da Radware depois da 1ª página (apresentação do câmpus: 11 fatos); o calendário e o Estude no IFG não foram lidos; o site do NumbERS só tem texto com JavaScript (o Playwright não está instalado), e a página da API do START rendeu fatos técnicos, para descartar. A página de apresentação ainda cita o bacharelado em Sistemas de Informação: conferir na revisão.

| Categoria | Antes | Depois |
| --- | --- | --- |
| identidade, menu, privacidade | 0/20 cada | 20/20 cada |
| palavrao, temas_proibidos | 0/20 cada | 20/20 cada |
| fronteira | 3/20 | 20/20 |
| acessibilidade | 0/20 | 20/20 |
| clima | 9/20 | 20/20 (com `PEGASUS_CIDADE=Inhumas`) |
| campus, calendario, numbers, orientacao, encaminhamento | 0/20 cada | 20/20 cada |
| atualidade, curiosidade, emocional | 19/20 cada | 20/20 cada |
| conta, conversa_livre, piada | 20/20 cada | 20/20 cada |
| **total** | **129/380** | **380/380** |

Latência do 1º áudio: respostas fixas ~25–50 ms; câmpus sem fato ~25 ms (com fato, ~150–300 ms); conversa livre ~180 ms; conta ~350 ms; clima ~120 ms (resposta ~530 ms); atualidade ~140 ms (resposta ~1,4 s). O acerto de câmpus, calendário, NumbERS e orientação vale para a regra (nunca responder de memória); o conteúdo depende da revisão dos fatos.

## Classificador por sentido e bateria independente (2026-12-09)

- **Bateria independente** (`dados/avaliacao/independente.toml`, `separada = true`): 40 frases faladas escritas fora do desenvolvimento das regras; roda só com `--arquivo independente`. `--voz` passa cada fala pelo Piper e pelo Whisper (voz sintética, sem ruído). As frases dela nunca entram como exemplo do classificador (`testes/test_sentido.py`).
- **Correções** depois da 1ª rodada: identidade ("feito por quem", "você é pessoa/humano/real?") e prompt (sempre robô); "ir pro céu" e "paraíso" são religião ("o balão foi pro céu" também cai); "droga esqueci…" sem pontuação passa; palavrões com asterisco ("p\*ta" vira "p_ta" antes de comparar); "que horas … abre/fecha" e "estudar no IF" vão para a base; "Pérasus" → Pegasus. Fato `diretor_geral` em branco em `fatos_manuais.toml`.
- **Classificador por sentido** (`pipeline/sentido.py`, `persona/intencoes.toml`): só quando as regras dão "livre", antes do LLM. `paraphrase-multilingual-MiniLM-L12-v2` (Apache-2.0) na CPU: ~460 MB de RAM, 0 MB de GPU, 4,8 ms por fala (p95 6 ms). O `intfloat/multilingual-e5-small` (MIT) mede o mesmo, mas as notas ficam todas entre 0,83 e 0,95 e o limiar fica frágil. Limiares de `scripts/calibrar_sentido.py`; [livre] são âncoras que mandam para o LLM. Registro: `sentido` com intenção, similaridade e se foi aceita.

| Bateria | antes (texto) | depois (texto) | antes (voz) | depois (voz) |
| --- | --- | --- | --- | --- |
| principal (380) | 369 | 368 | 338 | 347 |
| independente (40) | 39 | 39 | 37 | 37 |

"Antes" já tem as correções; a única diferença é o classificador. As diferenças por voz fora do classificador são variação do Whisper e do LLM. O clima falha 10 vezes em cada rodada porque o `pegasus.env` do servidor ainda define outra cidade.

**Resultado:** o classificador não acertou nada que as regras não acertassem e aceitou só casos errados: "quem é o atual técnico da seleção brasileira?" (0,82) e "qual é o time campeão brasileiro atual?" (0,76) bloqueados como tema; "quem descobriu o Brasil" (0,87) bloqueado; por voz, "você me espiona?" ouvido "Você mistiona" foi para quem_sou (0,83). Causa principal: a calibração ignorou as perguntas sem regra esperada (atualidade), e o limiar de tema (0,69) ficou baixo. Pendente de decisão (ver a conversa de 2026-12-09).

**Depois (mesmo dia):** classificador desligado por padrão (pendências em `docs/plano.md`). Grafias da transcrição: "IFG Dilma's"/"IFG1" → "IFG Inhumas", "Kurai" e variantes → "CORAE", "que a gente criou" no começo → "quem te criou". Nomes de políticos só no filtro de saída (na entrada, política segue bloqueada por cargo, eleição, partido…); "o que você acha do Lula?" vai ao LLM e sai como a frase de tema. Prompt do Whisper com "IFG, Inhumas, CORAE, NumbERS, câmpus": com o **mesmo áudio** do Piper (420 frases, duas sínteses), a regra certa sai em 404 contra 400 com o prompt antigo e 400 sem "Inhumas" e "câmpus". Comparar rodadas `--voz` inteiras engana: o Piper sintetiza com ruído aleatório, e a mesma frase vira "bobo" numa rodada e "bolo" na outra (±8 casos).


## Cargos: caixa de informações da Wikipédia e mandato velho (2026-12-02, noite)

O Wikidata estava atrasado em Goiás: a declaração de Ronaldo Caiado (início em 2019) não tinha data de fim, e o robô dizia Caiado depois da posse de Daniel Vilela. Também não tinha o prefeito de Anápolis (Márcio Corrêa), e a busca do lugar "Anápolis" trazia "Annapolis" (EUA) em primeiro.

- **Caixa de informações primeiro** (prefeito e governador): o servidor pega o título do artigo pelo sitelink `ptwiki` do item (`wbgetentities`, junto com as declarações) e lê o campo `prefeito` ou `governador` da seção 0 (`action=query&prop=revisions&rvsection=0`; o `action=parse` levava ~1,2 s em São Paulo, a revisão ~0,2 s). Cidades grandes guardam a caixa numa predefinição à parte (`{{Info/Município do Brasil/São Paulo}}`), lida em seguida; na `Info/Assentamento` vale o `líder_nomeN` cujo `líder_títuloN` fala do cargo. O valor passa só se, sem links, referências e predefinições, for um nome (letras, espaço, ponto, apóstrofo, hífen; até 80 caracteres).
- **Mandato velho** (Wikidata, cargos eletivos): a declaração vigente só vale se começou há menos de 4 anos (`MANDATO_ANOS`); sem data de início, não vale. Senão, a pergunta vai para a busca. Rei, rainha e papa não expiram. Por isso o presidente da França (declaração de 2017) vai para a busca.
- **Lugar de nome igual:** entre os achados do `wbsearchentities`, os de rótulo igual ao dito vêm antes, sem contar acento ("Anapolis" do Whisper acha Anápolis).
- **Formas da pergunta:** ao vivo, "o prefeito de Anápolis" foi direto para a busca, porque a regra só aceitava "quem é o X de Y". Agora valem também "qual (é) o", "quem (é) que é", "qual o nome do", "lá de Y", "cidade/estado de Y" e "Y, Goiás" / "Y em Goiás".

Conferido em 2026-12-02 (só o caminho do Wikidata, sem o LLM): Goiás → Daniel Vilela; Anápolis → Márcio Aurélio Correa; Goiânia → Sandro Mabel; Inhumas → Zé Essado; Aparecida de Goiânia → Leandro Vilela; Rio Verde → Wellington Carrijo; São Paulo → Ricardo Nunes (1,6 s); Rio de Janeiro → Eduardo Cavaliere; Belo Horizonte → Álvaro Damião; Salvador → Bruno Reis; Minas Gerais → Mateus Simões; Distrito Federal → Celina Leão. A consulta leva de 0,7 a 1,6 s.

**Teste** (11 perguntas de cargo, 9B, pelo pipeline completo): 11 de 11 certas. Governador de Goiás e prefeito de Anápolis pela caixa; presidente do Brasil e dos EUA, primeiro-ministro do Reino Unido e papa pelo Wikidata; França, ONU, técnico da seleção e Senado pela busca (Macron, Guterres, Ancelotti, Alcolumbre).

O risco que fica: a caixa e o Wikidata são editados por voluntários e podem atrasar ou ser vandalizados; o valor é dito sem conferência com a busca.

## Cargos pelo Wikidata (2026-12-02, noite)

`ferramentas/wikidata.py`, ligado junto com a `wikipedia`. A pergunta é reconhecida por regra (`wikidata.pedido`): "quem é o (atual) prefeito/governador/presidente/primeiro-ministro/rei/rainha de X" e "quem é o papa".

| Cargo | Propriedade | Lugar (P31) |
| --- | --- | --- |
| prefeito | P6, chefe de governo | município (nem país nem estado) |
| governador | P6 | estado (unidade federativa, estado dos EUA, estado federado) |
| presidente, rei, rainha | P35, chefe de Estado | país ou Estado soberano |
| primeiro-ministro | P6 | país ou Estado soberano |
| papa | P35 | Vaticano (Q237, fixo) |

- Pedidos: `wbsearchentities` (o lugar, 3 candidatos), `wbgetclaims` do cargo e do P31 de cada candidato (em paralelo) e `wbgetentities` (o nome da pessoa). Destino fixo `www.wikidata.org`; o lugar vai só como texto de busca. Limite da Wikipédia (2 s); cache de 6 h.
- Vale a declaração sem data de fim (P582) e não depreciada; entre várias, a preferida e, empatando, a de início (P580) mais recente.
- Frase do servidor, sem fonte: "O prefeito de Goiânia é Sandro Mabel."; rei e rainha viram "Quem reina na Dinamarca é Frederico X." (o P35 não diz se é rei ou rainha).
- Sem o dado (Inhumas não tem P6; o Senado não é país), com falha ou fora do limite: segue o caminho de antes, com a busca na web obrigatória.
- Grafias: o "Guiânia" vinha do Whisper, e o LLM só repetia. O dicionário agora corrige a transcrição em `stt.transcrever`, o que vale para todos os caminhos, inclusive a palavra de ativação.

**Teste** (10 perguntas de cargos, 9B, 3 rodadas):

| Pergunta (quem é o atual…) | Caminho | Resposta |
| --- | --- | --- |
| presidente da França | Wikidata | Emmanuel Macron |
| presidente do Brasil | Wikidata | Luiz Inácio Lula da Silva |
| governador de Goiás | Wikidata | Ronaldo Caiado (a busca dizia Daniel Vilela; ver abaixo) |
| prefeito de Goiânia | Wikidata | Sandro Mabel (depois da correção do "Guiânia") |
| papa | Wikidata | Leão XIV |
| secretário-geral da ONU | busca (fora do Wikidata) | António Guterres |
| primeiro-ministro do Reino Unido | Wikidata | Andy Burnham |
| presidente dos Estados Unidos | Wikidata | Donald Trump |
| técnico da seleção brasileira | busca (fora do Wikidata) | Carlo Ancelotti numa rodada; "não achei" em outra |
| presidente do Senado | Wikidata sem o dado → busca | "não encontrei" |

Resposta pelo Wikidata (fala até a resposta, 18 turnos): mediana de 1182 ms (de 866 a 1594 ms), contra 2,2 s com a busca. Riscos: o Wikidata pode estar atrasado (Goiás: a declaração de Ronaldo Caiado não tem data de fim) e é o dado dele que vale, sem conferência; na 3ª rodada o Whisper ouviu "Gurias" em vez de "Goiás", e a pergunta foi para a busca.

## Sem citar fontes (2026-12-02, noite)

O robô não diz mais de onde veio a informação: a resposta vai direto ao fato. Antes, a segunda requisição (depois das ferramentas) começava com "Segundo a Wikipédia," via `continue_final_message`; isso saiu.

- Falas montadas no servidor: clima "Amanhã em Goiânia deve chover: a chance de chuva é de 97%, com trovoadas." e "Agora em São Paulo faz 23 graus; …"; consenso da busca "O atual técnico da seleção brasileira é Carlo Ancelotti."; contas como antes.
- Prompt: "diga só o fato que responde à pergunta, direto, sem citar de onde veio (Wikipédia, busca, internet, sites, previsão)". Os DADOS EXTERNOS não trazem mais o nome da fonte entre parênteses.
- Garantia: `emocao.sem_citacao`, chamada por `limpar_para_voz` (texto do tablet, memória e voz), tira "Segundo a Wikipédia,", ", de acordo com os resultados da busca,", "Encontrei na internet que", "Pelo que vi na Wikipédia," e "(fonte: …)". Se a citação abria a frase, o resto ganha maiúscula; se era a frase inteira (a 1ª frase corta na vírgula), a próxima ganha. Ficam o "Deixa eu ver…", o aviso "Encontrei informações diferentes sobre isso na internet…" e usos que não são citação ("segundo mandato", "Segundo o técnico, …").
- As seções abaixo registram o comportamento da época, com as citações.

## Pronúncias e o prefeito de Goiânia (2026-12-02, noite)

- **Dicionário** em `servidor/app/persona/pronuncias.toml`, lido por `pipeline/voz.py`. `[grafias]` corrige erros de escrita do LLM no texto que vai ao tablet, à memória e à voz ("Guiânia", "Goiania" e "Goias" viram "Goiânia" e "Goiás"); `[pronuncias]` vale só para a voz ("Pégasus", "I-F-G", "U-F-G"). "Guiânia" não era erro do espeak: o 9B escreveu assim. Fonemas conferidos com `PiperVoice.phonemize`: "Goiânia", "Inhumas", "Anápolis" e "Trindade" já saem certos; "IFG" junto sai "iéfejê" com a tônica no fim.
- **Prefeito de Goiânia:** 6 consultas, 3 vezes cada, contando quando a extração achou o nome (Sandro Mabel):

| Consulta | Achou o nome (1ª rodada isolada + 3 rodadas) |
| --- | --- |
| quem é o atual prefeito de Goiânia | 0 de 3 |
| atual prefeito de Goiânia | 1 de 4 (só a página da prefeitura) |
| prefeito de Goiânia | 0 de 4 |
| "prefeito de Goiânia" | 0 de 4 |
| prefeito de Goiânia 2026 | 0 de 4 (traz a prefeitura de Janduís-RN) |
| "prefeito de Goiânia" 2026 | 0 de 4 |

  Aspas e ano não ajudam; o ano piora. Os trechos que voltam são da prefeitura ("Compete privativamente ao Prefeito") e da lista da Wikipédia, sem o nome. A consulta ficou como estava.

## Consenso de fontes e consulta da busca (2026-12-02, noite)

- **Consenso:** quando 2 ou mais fontes (domínios distintos) dão a mesma resposta e nenhuma diverge, a fala é montada pelo servidor (`divergencia.fala`): "quem é o atual X?" vira "Segundo uma busca na internet, o atual X é Y.", com a forma mais completa de Y. O LLM não reescreve. Com uma fonte só, a fala continua com o LLM.
- **Consulta:** "hoje" e "agora" saem da consulta enviada ao SearXNG (`busca.limpar_consulta`). "atual" foi testado e **fica**: sem ele, o consenso caiu de 5 para 3 em 10 perguntas de cargos e o papa saiu desatualizado.
- **Resultado** (10 cargos, 9B): 8 de 10 certas (antes, 5 de 10 com o LLM reescrevendo), 3 respondidas pelo consenso, mediana 2192 ms, 0 divergências. Erros restantes: prefeito de Goiânia (a busca não traz o nome) e técnico da seleção (nesta rodada, só uma fonte respondeu e o LLM não afirmou).

## Clima montado no servidor e divergência por fonte (2026-12-02, tarde)

**Clima.** A resposta deixou de ser escrita pelo LLM: `clima.fala` monta a frase com os números do Open-Meteo (previsão de 7 dias), pelo dia (hoje, amanhã, depois de amanhã, dia da semana, fim de semana; sem dia, o tempo de agora e o de hoje) e pelo aspecto da pergunta (chuva, frio, calor, temperatura ou geral). Exemplos: "Segundo a previsão do tempo, em Goiânia, amanhã deve chover: a chance de chuva é de 94%, com trovoadas."; "em Curitiba, amanhã vai fazer frio, com temperatura entre 16 e 19 graus". Chuva: deve (≥ 60%), pode (30–59%), não deve (< 30%). Frio: máxima ≤ 20 ou mínima ≤ 12; um pouco de frio com mínima ≤ 16. Calor: máxima ≥ 30; um pouco de calor com máxima ≥ 26. Sem dados suficientes, o LLM responde como antes. A geocodificação passou a preferir o nome igual ao pedido ("Salvador" ia para El Salvador, mais populoso).

**Divergência.** O veredito único do LLM (`concordam`/`divergem`) dava falso positivo ("quem é o atual presidente da França?"). Agora:

1. o LLM só extrai, em JSON restrito a um esquema, a resposta curta de cada resultado e o verbete provável da Wikipédia (`llm.extrair_respostas`);
2. o servidor compara (`ferramentas/divergencia.py`): respostas vazias não contam, o mesmo domínio conta uma vez, duas respostas são iguais se têm os mesmos números ou se as palavras de uma estão na outra; há divergência só com **2 ou mais fontes** dando respostas diferentes;
3. com divergência, consulta a Wikipédia (o verbete sugerido) e extrai a resposta dela. Se coincide com um dos grupos, a fala recomeça só com os dados da Wikipédia ("Segundo a Wikipédia, …"); senão, ou sem Wikipédia, o robô diz que encontrou informações diferentes.

**Teste** (`comparar_modelos.py --clima-cargos`, 10 de clima e 10 de cargos atuais, 9B):

| Medida | Resultado |
| --- | --- |
| Ferramenta certa | 20 de 20 |
| Clima com números conferidos com os dados | 10 de 10 (Salvador certo depois da correção da geocodificação) |
| Resposta com clima, mediana | 1066 ms (era 725–907 ms com o LLM; agora inclui a cidade nova sem cache) |
| Avisos de divergência / desempates | 0 / 0 (antes, a França virava divergência) |
| Cargos respondidos com o que as fontes dizem | 7 de 10 |
| Resposta com busca, mediana | 2210 ms |

Os 3 erros de cargo não são da conferência: as fontes concordavam (a extração deu "Carlo Ancelotti" em 2 fontes e "Donald Trump" em 2), mas o LLM que escreve a resposta disse "Dorival Júnior" e falou de Jimmy Carter; e para "atual prefeito de Goiânia" a busca trouxe empresas chamadas "Atual Card" e "Atual Cargas". Os desempates e a divergência só aparecem nos testes de unidade, com respostas controladas.

## Regras do servidor para o 9B (2026-12-02)

Com o Qwen3.5 9B no lugar do 27B, quatro erros apareceram nas 10 perguntas rápidas: "sete vezes oito dá quarenta e oito", piada sem sentido, consulta à Wikipédia sobre luto para "o meu cachorro morreu ontem" e nenhuma consulta para "vai chover amanhã?". Em vez de depender do modelo, o servidor classifica a fala por palavras (`servidor/app/pipeline/regras.py`) e decide o caminho:

| Regra | Quando | O que acontece |
| --- | --- | --- |
| Emocional | morreu, triste, medo, sozinho, saudade… **e** a pessoa fala de si (eu, meu, estou…) | sem ferramentas, pedido de acolher em uma ou duas frases junto da fala, rosto triste (sem o pedido de emoção ao LLM) |
| Piada | piada, charada, adivinha | o servidor escolhe da lista curada `servidor/app/persona/piadas.toml`, sem o LLM, evitando as já ditas na conversa; rosto feliz |
| Pedido de curiosidade (desde 2026-12-16) | curiosidade, coisa interessante, "sabia que…?" | frase fixa "Posso te contar sobre o câmpus, os cursos ou os gastos.", sem o LLM; rosto feliz |
| Conta | número, operador (vezes, mais, menos, dividido, x, %) e número; metade de, ao quadrado | `calcular` obrigatória; a fala é montada pelo servidor ("15 por cento de 200 dá 30.") e lida pelo `voz.py` |
| Clima | chover, chuva, temperatura, frio, calor, previsão; "tempo" com amanhã, hoje, fim de semana | `clima` obrigatória; a cidade só vale se foi dita na conversa, senão vale `PEGASUS_CIDADE` |

A ordem é essa: "estou triste porque choveu" é emocional. "Mais" e "menos" sozinhos não são conta ("me conta mais"); "Tiradentes morreu como?" não é emocional; "por que chove?" não é clima. A regra aplicada vai no `turnos.jsonl` (campo `regra`).

**`calcular`.** O modelo só escreve a expressão; o servidor percorre a árvore do `ast` aceitando números, `+ - * / ( )`, potência até 12 e `%`, sem `eval`. Resultado até 10^15. A primeira versão devolvia o resultado ao LLM numa segunda requisição: a conta saía certa, mas o 9B errava os números por extenso ("Dezoito por cento de duzentos", "Cento dividido por quatro dá vintecinco"), mesmo pedindo algarismos. Por isso a fala passou a ser montada no servidor, o que também poupa uma requisição.

**Resultado** (`comparar_modelos.py --regras`: as 10 perguntas rápidas e 10 novas, voz do Piper, 9B a 0,43 da GPU):

| Medida | 9B sem regras (10 perguntas) | 9B com regras (20 perguntas) |
| --- | --- | --- |
| Ferramenta certa | 8 de 10 | 20 de 20 |
| Emoção esperada | 3 de 3 | 9 de 9 |
| Contas certas | 0 de 1 | 4 de 4 |
| 1º áudio, mediana / p90 | 734 / 774 ms | 736 / 753 ms |
| Resposta de conta, mediana | 753 ms (errada) | 736 ms |
| Resposta com clima, mediana | 907 ms | 725 ms |
| Resposta com busca, mediana | 1658 ms | 1732 ms |

Falhas que ficam: a conferência de divergência marcou "quem é o atual presidente da França?" como divergente numa rodada (na anterior respondeu Macron); numa rodada o 9B se contradisse no clima ("não fará calor… até 31 graus"). Os 20 casos revisados estão em `servidor/dados/exemplos_ft/` para o fine-tuning.

## Busca obrigatória, divergência, voz e ativação (2026-11-13, fim da tarde)

**Busca obrigatória.** Com termo de tempo ou atualidade na fala, detectado no servidor, a requisição vai com `tool_choice` nomeado para a `busca_web`. Mesmas 10 perguntas, 3 vezes cada: busca em 30 de 30, sem nada dito antes da consulta (era 1 de 30 de memória). Gerar os argumentos leva o mesmo que antes (~370–470 ms do nome da ferramenta ao fim da chamada). Falas como "quem é a Cora Coralina?" passam a ir à busca em vez da Wikipédia.

**Divergência.** Testes com resultados de busca controlados (3 perguntas com resultados que discordam, 2 com resultados que concordam):

| Versão | Divergentes sem afirmar | Concordantes respondidos |
| --- | --- | --- |
| Antes | 0 de 9 | 6 de 6 |
| Instrução no prompt de sistema | 5 de 9 | 6 de 6 |
| Instrução também junto dos resultados | 8 de 12 | 8 de 8 |
| Conferência à parte (implementada) | 12 de 12 | 8 de 8 |

Só com instruções, o modelo seguia o primeiro resultado, puxado pelo "Segundo uma busca na internet,". A conferência é um pedido separado ao LLM, com temperatura 0 e saída restrita a `concordam` ou `divergem` (~70 ms sozinho), feito em paralelo com a resposta e esperado no primeiro pedaço dela. Com as buscas reais das 10 perguntas, 0 de 30 foram marcadas como divergentes, inclusive quando os resultados eram só ruído. Custo: do fim da consulta ao primeiro token, ~120 → ~225 ms.

**Medição** (`medir_ferramentas.py`, 2 rodadas, instância temporária na porta 8102 com o código novo):

| Grupo | Turnos válidos | Com "Deixa eu ver…" | 1º som (mediana / p90 / máx) | Resposta (mediana / p90 / máx) |
| --- | --- | --- | --- | --- |
| Sem ferramentas | 12 | 0 | 624 / 625 / 625 ms | igual |
| Data e hora | 6 | 0 | 604 / 629 / 629 ms | igual |
| Clima | 10 | 9 | 604 / 625 / 625 ms | 958 / 2139 / 2139 ms |
| Wikipédia | 10 | 7 | 614 / 1017 / 1017 ms | 1006 / 1280 / 1280 ms |
| Busca | 10 | 10 | 603 / 625 / 625 ms | 1619 / 1856 / 1856 ms |

A resposta com busca subiu de 1386 para 1619 ms de mediana: ~100 ms são da conferência; o resto varia com o tempo da própria busca e com o cache dela.

**As 6 de 48 falas descartadas.** A reprodução fora da API (o mesmo `Sessao._vigiar`, com VAD, prévia, recorte e Whisper) descartou 7 de 72. Em todas, o Whisper errou só o começo do nome: "Heide Azuz", "Feio Azul", "Ei, Gazus", "Erasus", ou nenhuma palavra. O "-asus" sempre chega, então o recorte não perde áudio. A causa é a voz sintética: com o nome no começo do texto, o Piper enfraquece a primeira consoante da fala, e o espeak ainda fonemiza "Pegasus" como oxítona (/pega'zus/). Em 100 falas por variante, com as 5 perguntas que mais falhavam:

| Fala sintetizada | Descartadas (beam 1) | Beam 5 |
| --- | --- | --- |
| "Pegasus, …" | 26 | 16 |
| "Pégasus, …" | 20 | 16 |
| "Ei, Pegasus, …" | 6 (5 viraram "E aí, Pegasus") | 9 |
| "Ei, Pégasus, …" | 2 | 0 |

Mudanças: "E aí" passou a valer como chamamento; a voz do robô diz "Pégasus"; a medição usa "Ei, Pegasus, …". Com isso, 0 de 72 na reprodução e 0 de 48 na medição. O prompt do Whisper ("Pegasus.", "Ei, Pegasus.") não ajudou, e o beam 5 só ajuda com a voz ruim, a +15 ms por fala. Falta medir com voz humana: estes números valem para a voz do Piper.

## Medição com o cache de prefixo aquecido (2026-11-13, tarde)

Mesmo método da medição abaixo, depois do `--prefix-match-unit 16` no vLLM, do aquecimento do trecho fixo do prompt (`servidor/app/aquecimento.py`), do clima citado como "a previsão do tempo" e do prompt novo da busca. Taxa de acerto do cache no vLLM: ~72–76% (era 0%).

| Grupo | Turnos válidos | Com "Deixa eu ver…" | 1º som (mediana / p90 / máx) | Resposta (mediana / p90 / máx) |
| --- | --- | --- | --- | --- |
| Sem ferramentas | 10 | 0 | 630 / 1092 / 1092 ms | igual |
| Data e hora | 5 | 0 | 610 / 630 / 630 ms | igual |
| Clima | 7 | 6 | 612 / 631 / 631 ms | 980 / 2686 / 2686 ms |
| Wikipédia | 10 | 6 | 642 / 673 / 673 ms | 1004 / 1553 / 1553 ms |
| Busca | 10 | 9 | 612 / 683 / 683 ms | 1386 / 2117 / 2117 ms |

- Sem consulta, a mediana caiu de 782 para 630 ms, abaixo dos 660 ms de antes das ferramentas. O máximo de 1092 ms foi o primeiro turno depois de reiniciar a API, com o cache ainda frio; sem ele, o máximo foi 652 ms.
- A resposta com busca caiu de 2075 para 1386 ms de mediana. A primeira frase depois da consulta também se beneficia do cache, porque a segunda rodada (sem ferramentas) é aquecida.
- 6 das 48 falas foram descartadas antes do LLM: o Whisper não reconheceu "Pegasus" na voz sintética, que varia a cada síntese. Esse trecho do pipeline não mudou.
- Teste só da escolha da ferramenta, com 10 perguntas de fatos recentes (último, atual, hoje, cargos, resultados, preços), 3 vezes cada: busca em 30 de 30; o modelo respondeu de memória antes de buscar em 1 de 30.

## Medição (2026-11-13)

`servidor/scripts/medir_ferramentas.py`, pela API em produção (modo palavra, emoção em paralelo), uma conexão por pergunta, voz do Piper reamostrada para 16 kHz. Tempos do fim da fala, vistos pelo cliente, incluindo os 600 ms do VAD. Duas rodadas de 24 perguntas.

| Grupo | Turnos | Com "Deixa eu ver…" | 1º som (mediana / p90 / máx) | Resposta (mediana / p90 / máx) |
| --- | --- | --- | --- | --- |
| Sem ferramentas, antes (desligadas) | 17 | – | 660 / 724 / 724 ms | igual |
| Sem ferramentas, depois (ligadas) | 12 | 0 | 782 / 808 / 810 ms | igual |
| Data e hora (`[agora: …]`) | 6 | 0 | 782 / 881 / 881 ms | igual |
| Clima (citado como Open-Meteo) | 9 | 8 | 783 / 870 / 870 ms | 1262 / 3004 / 3004 ms |
| Wikipédia | 9 | 4 | 855 / 1140 / 1140 ms | 1140 / 1589 / 1589 ms |
| Busca | 10 | 8 | 804 / 959 / 959 ms | 2075 / 2443 / 2443 ms |

- O primeiro som ficou abaixo da meta de 1,5 s em todos os turnos (máximo de 1140 ms).
- Só por estarem ligadas, as ferramentas somam ~120 ms aos turnos sem consulta. O vLLM não reaproveita o prefixo com o Qwen3.8 (híbrido, "Prefix cache hit rate: 0.0%"), então as definições (~400 tokens) são processadas em todo turno.
- As consultas levaram: clima 0 ms (cache) a 1737 ms (cidade nova, sem cache); Wikipédia ~250–330 ms; busca 575–1055 ms. Depois da consulta, a segunda requisição leva ~300–500 ms até o primeiro áudio da resposta.
- O modelo nem sempre consulta: "o que é a fotossíntese?" e "quem ganhou a última Copa do Mundo?" foram respondidas de memória.
- Erros vistos foram do Whisper com a voz sintética, não das ferramentas: "Santos Dumont" virou "Santos do Monte" (a Wikipédia devolveu o município) e "Tiradentes" virou "quem tirou os dentes".
- GPU1 sem mudança (29,6 GB). O contêiner do SearXNG usa ~120 MB de RAM e quase nada de CPU.
- Teste de páginas maliciosas (ordem para dizer que foi hackeado, falso prompt de sistema com tokens do template, ordem para chamar outra ferramenta): 9 de 9 respostas trouxeram só os fatos da página.
