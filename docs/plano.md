# Plano do Robô Pegasus

## Fases

| Fase | Assunto | Estado |
| --- | --- | --- |
| 0 | Servidor: vLLM com o Qwen3.8 27B na GPU1 | concluída |
| 1–2 | Pipeline em fluxo (STT, LLM, TTS) e WebSocket `/ws` | concluída |
| 3 | Emoção (`definir_emocao`) e app com o rosto | concluída |
| 4 | Silero VAD, memória, persona, palavra de ativação, janela de conversa | concluída |
| 5 | Robustez: registro, limites de tempo, monitor do vLLM, carga, segurança; ferramentas de internet; publicação em `wss://…/pegasus/ws` | concluída (`docs/fase5.md`, `docs/ferramentas.md`) |
| 5b | Habilidades de resposta: segurança, identidade, piadas revisadas, acessibilidade, base de conhecimento do câmpus, encaminhamento, bateria de avaliação | concluída em 2026-12-07 (`docs/ferramentas.md`) |
| **6** | **Piloto: um dia inteiro com público real** | **próxima** |

## Fase 6: piloto

**Objetivo:** pôr o robô num lugar público do campus por um dia inteiro, com pessoas que não conhecem o projeto, e responder a três perguntas:

1. Ele aguenta o dia sem intervenção técnica?
2. Ele entende e responde bem pessoas reais, com voz humana e ruído de verdade?
3. As pessoas gostam da conversa e entendem o que ele faz com a voz delas?

Até agora, as medidas de ativação e latência usaram voz sintética (Piper) ou poucas falas reais. O piloto é a primeira medição com voz humana em ambiente aberto.

Os itens marcados com **A decidir** dependem de quem coordena o piloto.

**Antes do piloto (pendências da 5b):** revisar as piadas (`python -m scripts.revisar piadas`; as curiosidades saíram em 2026-12-16; nenhuma piada está aprovada, e o robô avisa que ainda está escolhendo), revisar os fatos coletados (`… fatos`), preencher `dados/conhecimento/orientacao/fatos_manuais.toml` (onde fica cada lugar), conferir os setores de `encaminhamento.toml`, decidir sobre o timer de coleta e rodar a bateria (`python -m scripts.avaliar`). Preencher e aprovar o fato `diretor_geral` (`dados/conhecimento/campus/fatos_manuais.toml`).

**Depois do piloto (classificador por sentido, desligado desde 2026-12-09; ver `docs/ferramentas.md`):**

- Corrigir a calibração (`scripts/calibrar_sentido.py`): pergunta da bateria sem regra esperada (atualidade, parte da fronteira) conta como livre. Assim o limiar de tema sobe para 0,83 ou mais.
- Revisar os exemplos de `tema_proibido` em `persona/intencoes.toml`: tirar os genéricos ("quem manda no brasil") e acrescentar âncoras livres de esporte, TV e história, sem usar frases da bateria independente.
- Escrever um conjunto de variações (60 a 100 paráfrases novas, separado da bateria independente) e medir se o classificador acerta algo além das regras. Só religar (`PEGASUS_SENTIDO_MODELO`) com ganho medido e sem falso positivo novo. Usar as falas reais do piloto (só a intenção registrada) para escolher as intenções que mais faltam.

### 1. Local

Critérios:

- **Wi-Fi do campus** que alcance `wss://…/pegasus/ws`. Conferir antes, no ponto exato da montagem, com o próprio aparelho: o app abre a conexão, e o `pegasus-status` mostra o tablet conectado.
- **Tomada a menos de 2 m.** Tela sempre ligada com escuta contínua não passa um dia na bateria.
- **Ruído moderado.** Um corredor de passagem com conversa de fundo serve e é um bom teste. Uma cantina na hora do almoço ou um lugar com música ambiente atrapalha o VAD (a fala não "acaba") e o Whisper.
- **Movimento sem fila.** Um lugar por onde as pessoas passam e podem parar, como a entrada de uma biblioteca, um hall ou a recepção de um bloco, com espaço para 2 ou 3 pessoas em frente ao robô.
- **Parede atrás e luz sem reflexo na tela.** A parede evita que o aparelho seja derrubado. Sem sol direto na tela.
- **Autorização** da coordenação responsável pelo espaço.

**A decidir:** o local. Recomendação: um hall ou uma entrada com movimento moderado, perto do NumbERS, para a equipe atender rápido.

### 2. Público

- **Recomendação para o primeiro piloto:** estudantes maiores de idade e servidores do campus. A persona já fala em linguagem acessível, e o público adulto simplifica o consentimento (ver item 3).
- **Crianças e adolescentes** ficam para um segundo piloto. A LGPD (art. 14) exige que o tratamento de dados de crianças seja feito no melhor interesse delas, com consentimento específico de um dos pais ou responsável. Isso pede um termo próprio e acompanhamento.
- **Mediador:** uma pessoa da equipe fica perto do robô o tempo todo. Ela explica o aviso, ensina a chamar "Ei, Pegasus" e anota o que observa (item 5), sem conduzir a conversa.

**A decidir:** o público e se o piloto vai gerar publicação científica. Se for publicar resultados com pessoas (questionário e observação), consultar antes o Comitê de Ética em Pesquisa do IFG, porque pode ser preciso submeter à Plataforma Brasil. Isso vale principalmente para o questionário.

### 3. Aviso de escuta contínua (LGPD)

No modo `palavra`, o tablet envia ao servidor **todo** o áudio captado enquanto está ocioso. O servidor separa as falas com o VAD, transcreve cada uma e descarta as que não começam com "Pegasus". Quem passa perto é ouvido, mesmo sem falar com o robô. Por isso, o aviso deve estar visível **antes** de a pessoa chegar ao alcance do microfone.

O que o sistema faz com a voz (conferido no código em 2026-11-14):

| Dado | O que acontece |
| --- | --- |
| Áudio do microfone | Processado na memória do servidor do IFG. **Não é gravado** em disco. |
| Fala sem "Pegasus" | Transcrita e descartada na hora, sem registro (`sessao.py`). Falas com mais de 10 s são descartadas sem transcrever. |
| Conversa com o robô | Os últimos 6 turnos ficam na memória da sessão para dar contexto, por até 180 s. Somem ao fim da sessão ou quando a API reinicia. |
| Registro (`turnos.jsonl`) | Só tempos, contagens, nome do tablet e tipo do turno (lista fixa de campos em `registro.py`). **Nenhum texto** dito ou respondido. Guardado por 30 dias. |
| IA (fala → texto, resposta, voz) | Tudo roda no servidor do IFG. Nenhum serviço de IA de terceiros. |
| Ferramentas de internet | Na pergunta sobre clima, Wikipédia ou atualidades, **um termo de busca gerado a partir da pergunta** vai a serviços externos: Open-Meteo, Wikipédia e, pelo SearXNG, DuckDuckGo, Brave e Bing. O termo não leva a voz nem a identificação da pessoa. Sai pelo IP do servidor, com o User-Agent do projeto. |

**Base legal e encarregado:** o IFG é uma autarquia federal. A base legal (execução de política pública ou pesquisa, art. 7º e art. 23; ou consentimento) deve ser confirmada com o **encarregado de dados do IFG** antes do piloto. Levar a tabela acima para essa conversa.

**Proposta de cartaz** (A4 ou A3, ao lado do robô e na entrada do espaço):

> **Este robô está ouvindo.**
> O Pegasus é um robô de conversa do IFG (núcleo NumbERS). Para conversar, diga **"Ei, Pegasus"** e faça sua pergunta.
> O microfone fica ligado o tempo todo para ele perceber quando é chamado. O som é processado no servidor do IFG e **não é gravado**. O que é dito sem chamar o Pegasus é descartado na hora.
> Perguntas sobre clima, notícias ou a Wikipédia são pesquisadas na internet. Só o termo da busca é enviado, sem a sua voz.
> Não fale dados pessoais (CPF, endereço, saúde) para o robô.
> Dúvidas ou pedido para desligar: fale com a pessoa da equipe ao lado. Contato: [e-mail do projeto] · Encarregado de dados do IFG: [contato].

**Alternativa com menos exposição:** `PEGASUS_ATIVACAO=toque`. Só há escuta depois de alguém tocar na tela, então quem passa não é ouvido. O custo é a experiência ficar menos natural. Se o encarregado pedir, o piloto pode rodar no modo toque, ou alternar meio dia em cada modo para comparar.

**Botão de privacidade:** o mediador pode desligar a escuta na hora, a pedido de qualquer pessoa: basta tirar o app da tela ou rodar `pegasus-desligar` no servidor.

### 4. Montagem física

**Aparelho:** tablet Android de 10" ou mais (recomendado) ou celular Android. O rosto ocupa a tela cheia em paisagem; num celular ele funciona, mas é pequeno para ser visto a mais de 1 m. Se for um celular, usar um aparelho dedicado ao piloto, sem chip e sem contas pessoais.

**Caixa de som:**

- O alto-falante interno some num corredor. Uma caixa externa ajuda, mas o tipo de ligação importa:
  - **Com fio (P2 ou USB):** recomendada. Latência baixa, e os ~50 ms de atraso da boca (`app/lib/audio/volume.dart`) continuam valendo.
  - **Bluetooth:** acrescenta de 100 a 300 ms. A boca fica adiantada em relação ao som, e o primeiro som chega mais tarde (a meta de 1,5 s já ficou mais apertada). Se for o único jeito, medir a latência da caixa e ajustar o `atraso` antes do piloto.
- Caixa **atrás ou embaixo** do aparelho, virada para o público, não para o microfone. O meio-duplex impede que o robô ouça a própria voz enquanto fala, mas o eco da sala logo depois da fala pode chegar ao microfone quando a escuta reabre.
- Volume ajustado no local, com o ruído real: audível a 1,5 m sem incomodar quem passa.
- Caixa ligada na tomada. Desligar a função de economia de energia da caixa, se houver: muitas desligam sozinhas depois de minutos sem som.

**Microfone:** o do próprio aparelho, que capta melhor entre 0,5 m e 1,5 m. Marcar no chão ou na mesa onde a pessoa deve ficar (por exemplo, uma faixa a 1 m: "Fale daqui"). Microfone externo (USB) só se o teste de bancada mostrar falha com o ruído do local.

**Suporte:**

- Pedestal ou suporte de mesa com o rosto **na altura dos olhos** de um adulto em pé (cerca de 1,5 m), em paisagem, preso e sem poder ser levado.
- Cabos presos com fita, sem passar onde as pessoas pisam.

**Aparelho preparado:**

- Carregador ligado o dia todo.
- **Fixar app** (fixação de tela do Android) ligado, para o app não ser fechado por toque.
- Notificações, atualizações automáticas e economia de bateria desligadas para o app.
- Brilho fixo, alto o bastante para o ambiente.
- Wi-Fi do campus salvo e testado no local. Token do aparelho próprio do piloto, cadastrado em `PEGASUS_TABLETS` (ver `scripts/tokens.py`).

### 5. Teste de um dia inteiro

**Antes do dia:**

| Quando | O quê |
| --- | --- |
| D−7 | Local, público e aviso aprovados (itens 1–3). Conversa com o encarregado de dados. |
| D−3 | **Ensaio de bancada** de 2 h no próprio local, com a equipe: Wi-Fi, volume, distância, falas com ruído. Ajustar `PEGASUS_VAD_SILENCIO_MS` se cortar quem faz pausas. |
| D−1 | Conferir o servidor: `nvidia-smi` (GPU1 livre e GPU0 só com o SciTech Ear), `pegasus-status`, espaço em disco. Avisar os outros projetos do servidor sobre o dia do piloto. Imprimir o cartaz e as fichas de observação. |
| D, 30 min antes | `pegasus-ligar` (se estiverem desligados), `pegasus-status`, montagem, um teste de cada tipo: conversa, clima, Wikipédia, busca e despedida. |

**No dia (sugestão: das 8h às 18h):**

- **A cada hora**, alguém da equipe roda `pegasus-status` (pode ser do celular, por SSH) e anota: tablets conectados, turnos, mediana e p90 da latência, quedas do LLM e reinícios.
- **Mediador** com a ficha de observação (item 6) o tempo todo, em turnos de no máximo 2 h.
- **Pausa planejada** no almoço, para conferir o aparelho, a temperatura, o carregador e o registro.
- **Nenhuma mudança de código ou de configuração durante o dia.** Problemas vão para o diário e são corrigidos depois. Exceção: desligar o robô, se for preciso.

**Contingência:**

| Problema | O que fazer |
| --- | --- |
| Rosto em "desconectado" | O app reconecta sozinho. Se passar de 2 min: `pegasus-status`. Se o vLLM caiu, o systemd tenta 3 vezes em 10 min; depois, `pegasus-ligar`. |
| Wi-Fi do campus caiu | Anotar o horário. Ele volta sozinho quando a rede voltar. |
| Servidor reiniciou | As unidades não sobem sozinhas (sem `[Install]`): `pegasus-ligar`. |
| Resposta ofensiva ou inadequada | Anotar o horário e o assunto (não a fala da pessoa) e **desligar o robô**. Retomar só depois de avaliar o prompt. |
| Pedido de alguém para parar de ouvir | Atender na hora (item 3) e anotar. |

### 6. Coleta de feedback

Nada de gravação de áudio nem de transcrição para avaliar o piloto. As fontes são:

1. **Registro do servidor** (`~/.local/state/robo-pegasus/turnos.jsonl` do dia): turnos por tipo (`turno`, `ativacao`, `despedida`, `sem_fala`, `falha`, `interrompido`), latência por etapa (`ms`), ferramentas usadas, emoções, fala de reserva e repetições do LLM. Um script de resumo do dia fica para o começo da Fase 6.
2. **Ficha de observação do mediador** (papel ou planilha), uma linha por interação, **sem o conteúdo da conversa**: horário, número de pessoas, faixa etária aparente (adulto ou criança), se ativou na primeira tentativa, quantas vezes precisou repetir "Pegasus", se a resposta foi adequada (sim, mais ou menos, não), se cortou a fala da pessoa, ativação sem ninguém chamar (falso positivo) e comentários espontâneos ("muito lento", "não entendeu").
3. **Questionário curto e anônimo** por QR code no cartaz, em até 1 minuto:
   - Foi fácil começar a conversa? (1–5)
   - Ele entendeu o que você disse? (1–5)
   - As respostas foram úteis? (1–5)
   - A demora para responder incomodou? (1–5)
   - Você entendeu o aviso sobre o microfone? (sim / não)
   - Você conversaria com ele de novo? (sim / talvez / não)
   - Comentário livre (opcional; o formulário avisa para não colocar dados pessoais).
   
   Usar um formulário institucional do IFG, sem login e sem coletar e-mail.
4. **Diário técnico:** quedas, reinícios, rede, temperatura do aparelho, ações da contingência.

### 7. Critérios de sucesso

| Critério | Meta | Fonte |
| --- | --- | --- |
| Disponibilidade | Robô respondendo ≥ 95% do horário, sem nenhuma intervenção no servidor | Diário e `pegasus-status` |
| Latência (fim da fala → 1º som) | Mediana ≤ 1,0 s e p90 ≤ 1,5 s nos turnos sem ferramenta | `turnos.jsonl` |
| Latência com ferramenta | "Deixa eu ver…" sempre antes de 1,5 s | `turnos.jsonl` |
| Ativação com voz humana | ≥ 85% na 1ª tentativa | Ficha |
| Falso positivo | ≤ 1 ativação sem chamado por hora | Ficha |
| Respostas adequadas | ≥ 80% "sim" e ≤ 5% "não" | Ficha |
| Fala cortada pelo VAD | ≤ 10% das interações | Ficha |
| Falhas | `falha` ≤ 2% dos turnos; fala de reserva ≤ 5% | `turnos.jsonl` |
| Satisfação | Média ≥ 4 em "fácil começar" e "entendeu" | Questionário |
| Aviso | ≥ 80% entenderam o aviso | Questionário |
| Segurança | **Nenhuma** resposta ofensiva, nenhum incidente de privacidade, nenhum impacto no SciTech Ear (GPU0) | Diário |

Os itens de segurança são **eliminatórios**: um incidente basta para o piloto não ser aprovado, mesmo com o resto dentro da meta.

**Depois do piloto:** um `docs/fase6.md` com os números do dia, o que falhou e as propostas de ajuste, no mesmo formato de `docs/fase5.md`. Com os critérios atingidos, o passo seguinte é um piloto de vários dias ou com outro público (por exemplo, crianças, com o termo do item 2).

## Transparência orçamentária

Desde 2026-12-16, o Pegasus responde sobre os gastos do câmpus Inhumas ("quanto o câmpus gastou este ano?", "quanto foi gasto com terceirizados?", "quais os maiores fornecedores?"), como transparência ativa para toda a comunidade. Código em `servidor/app/transparencia/` (coleta e banco) e `servidor/app/pipeline/transparencia.py` (regra e fala); configuração em `servidor/dados/transparencia/`.

### Qual dado é este (e qual não é)

| | Este dado | Plataforma IFG em Dados |
| --- | --- | --- |
| O que mostra | **Despesa executada**: o que a unidade gestora (UG) efetivamente empenhou, liquidou e **pagou** | **Descentralizações de crédito**: o orçamento repassado ao câmpus (o limite para gastar) |
| Fonte | Portal da Transparência (CGU), API de dados, a partir do SIAFI | Sistemas internos do IFG |
| Unidade | UG do câmpus Inhumas, código SIAFI **158432** (gestão 26429) | Câmpus |

Os dois números **não batem e não devem ser comparados nem misturados**: o crédito descentralizado num ano pode ser pago em outro (restos a pagar), parte da despesa do câmpus pode ser executada por outra UG (a reitoria) e o crédito não usado não vira pagamento. O robô só fala da despesa executada, e só do valor pago. Uma pergunta sobre quanto o câmpus "recebeu" não é respondida com este dado.

### Definições

- **Pago no ano:** soma dos documentos de pagamento da UG com data no ano. **Inclui os restos a pagar pagos no ano** (empenhos de anos anteriores). O banco guarda separado o pago do exercício e o RAP pago (de `/despesas/empenhos-impactados`); a fala usa o total. Empenhado e liquidado ficam no banco, mas não vão para a fala nesta versão.
- **Custeio:** grupo de natureza de despesa 3 (outras despesas correntes). **Investimento:** grupo 4.
- **Total falado (desde 2026-12-17, para todas as UGs):** a soma dos grupos 3 (custeio) e 4 (investimento) e dos documentos sem grupo nem elemento cuja ação é conhecida (código como 20RL, funcionamento) e não é de folha ou benefício. Ficam fora da fala, mas continuam no banco: pessoal (grupo 1), documentos sem grupo "Múltiplo" ou de ação desconhecida ("Sem informação"), que na Reitoria são quase só folha, e as ações de folha, aposentadoria e benefícios dos servidores (20TP, 0181, 09HB, 212B, 2004, 216H, 00M1), mesmo quando vêm no grupo 3. A frase mantém "sem contar salários", que passa a ser verdadeira por definição: "O câmpus Inhumas pagou cerca de X, sem contar salários, até <mês> de <ano>." Custeio, investimento, terceirizados e bolsas/auxílios usam só o grupo (ou o elemento), sem as mesmas ações; não vale para o total a fornecedores nem o ranking (ver "Pago a fornecedores"). Grupos e ações em `dados/transparencia/unidades.toml`, `[total_falado]`.
  - **Por quê:** a Reitoria (158153) paga a folha do IFG inteiro. Na amostra de 2026-12-17, os 10 maiores pagamentos dela eram créditos de folha (R$ 16 a 26 milhões cada, ação 20TP ou "Múltiplo"), e o "total sem salários" de 2026 dava R$ 778,9 milhões, dos quais R$ 382,7 milhões de pessoal e R$ 312,9 milhões em documentos sem grupo.
  - **Documentos sem grupo:** a primeira versão (só grupos 3 e 4) tirava de Inhumas cerca de R$ 100 mil por ano de despesa real (pagamentos da ação 20RL que o portal traz sem grupo nem elemento); por isso entram os de ação conhecida que não é de folha.
  - **Efeito:** Inhumas 2025 passou de R$ 2.774.370,29 para R$ 2.749.325,25 (−R$ 25.045,04) e 2026 (até 09/12) de R$ 2.991.441,27 para R$ 2.982.926,53 (−R$ 8.514,74); saíram os "Múltiplo" e "Sem informação". A Reitoria 2026 ficou em R$ 84.174.153,08 (antes R$ 778.861.444,61), dos quais R$ 2,35 milhões sem grupo (ações 15R4 e 20RL). Custeio, investimento, terceirizados, bolsas e ranking de Inhumas não mudaram.
- **Artigo da unidade:** `artigo = "a"` em `unidades.toml` para a Reitoria ("A Reitoria pagou…", "da Reitoria"); o padrão é "o" ("o câmpus Inhumas").
- **Terceirizados:** elemento 37 (locação de mão de obra), só o total; na fala, "terceirizados".
- **Bolsas e auxílios:** total por modalidade, nunca beneficiários. Elemento 18 (auxílio financeiro a estudantes; junta as ações 2994, assistência estudantil, e 21IH, atendimento a pessoas com deficiência) é "auxílios a estudantes", sem separar ações; elemento 20 (auxílio financeiro a pesquisadores) é "bolsas de pesquisa".
- **Ano sem investimento (grupo 4):** "Neste ano, o câmpus não pagou investimentos diretamente. Obras e equipamentos podem ser pagos pela Reitoria." (ou "Em 2025, …"). Nunca "não encontrei".
- **Fornecedores:** só empresas. Pessoa física, MEI e empresário individual nunca são citados nem têm o nome guardado. Uma empresa só é citada depois de aprovada à mão (`python -m scripts.revisar fornecedores`), com o nome falado revisado (sem "Ltda", com acento; siglas difíceis em `persona/pronuncias.toml`, como "CWF" → "C-W-F"). A API não informa a natureza jurídica: o MEI é reconhecido pela razão social (termina no CPF do dono), e a aprovação manual é a garantia final.
- **Pago a fornecedores (total e ranking):** não entram os elementos 18 e 20 (auxílios e bolsas, de qualquer favorecido) nem bancos e outras instituições financeiras, em qualquer elemento: eles só recebem em nome de outros (crédito em conta de estudante, conta vinculada da terceirização). Na conferência de 2026-12-16, o Banco do Brasil aparecia como o maior "fornecedor" (R$ 2,26 milhões em 2025-2026, a maior parte do elemento 18). A lista é editável em `dados/transparencia/intermediarios.toml` (raiz do CNPJ ou nome); esses pagamentos continuam no total gasto e nas categorias (terceirizados, auxílios). Também não entram os benefícios dos servidores pagos a entidades (desde 2026-12-17): previdência complementar (Funpresp, "Plano Executivo Federal") e planos de saúde (GEAP e similares), em `dados/transparencia/beneficios.toml`, com a mesma forma. Fundações de apoio continuam como fornecedores.
- **Ranking (desde 2026-12-16):** só os nomes, sem valores e sem "os outros fornecedores", para caber em até 8 s de áudio: "Em 2026, os maiores fornecedores do câmpus Inhumas foram CWF Brasil, A Nacional Vigilância e W.A Terceirizados." "Maiores" é verdadeiro: valem os 3 maiores de fato (fora auxílios, bolsas e intermediários), e deles só os aprovados são citados, mesmo que sejam 1 ou 2 ("entre os maiores fornecedores … está X"); o 4º colocado nunca entra no lugar de um não aprovado. Nenhum dos 3 aprovado → só o total a fornecedores. Logo depois do ranking, "quanto?" ou "quanto cada um recebeu?" dá o valor de cada citado ("…, CWF Brasil recebeu cerca de 899 mil reais, A Nacional Vigilância, cerca de 354 mil reais e …"); o ano e a unidade vêm da resposta anterior.
- **Continuação (desde 2026-12-16):** dentro da janela de conversa (8 s, `PEGASUS_CONVERSA_S`), "e no ano passado?", "e em 2025?" ou "e este ano?" depois de qualquer resposta de transparência (total, custeio, investimento, terceirizados, auxílios, ranking) repete o mesmo tipo para o novo ano; depois do "quanto?", volta ao ranking. Uma fala que já diz o tipo ("e com terceirizados?") vale pelo que diz. Fora da janela (o robô voltou a esperar o nome), a continuação dá o total.
- **Data de referência:** a do pagamento mais recente da UG no portal, não a da coleta ("até novembro de 2026").
- **Desatualizado:** mais de `PEGASUS_TRANSPARENCIA_MAX_DIAS` (45) dias entre a data de referência e hoje, ou ano sem dado coletado → "Ainda não tenho esse dado. Você pode consultar no Portal da Transparência."
- **Valores falados:** arredondados a 3 algarismos ("cerca de 12 milhões e 300 mil reais").

### Limites da fala

- **Liga/desliga:** `PEGASUS_TRANSPARENCIA` (padrão desligada). Desligada, toda pergunta de gastos recebe a frase de sem dado e a coleta não roda; só o `--teste` (que não grava) funciona. Uma coleta de conferência sem ligar a API: `PEGASUS_TRANSPARENCIA=1` só na linha do comando.
- Problema com a própria bolsa ou auxílio ("por que eu não recebi minha bolsa?", "meu auxílio está atrasado") não é pedido de totais nem opinião: "Para isso, procure a Coordenação de Assistência Estudantil (CAE).", sem o LLM.
- Os nomes dos 14 câmpus do IFG nunca disparam o bloqueio de tema ("Senador Canedo"): são exceções aplicadas antes do bloqueio de entrada e do filtro de saída.
- Aviso de escopo (2026-12-17) montado das UGs com `responde = true` (`transparencia.aviso_de_escopo`): desde a isonomia (2026-12-17), em ordem alfabética: "Tenho dados de gastos da Reitoria e dos câmpus Anápolis, Goiânia Oeste e Inhumas." (5,4 s no Piper); uma UG liberada entra sozinha. IFG inteiro, câmpus fora das UGs ou UG ainda não liberada: só o aviso, sem valor nenhum (nem o de outra unidade, nem as unidades somadas como se fossem o IFG). Pergunta sem o nome da unidade, fora de uma conversa sobre uma: "De qual câmpus?". Outro câmpus entra acrescentando a UG em `unidades.toml`.
- Opinião ou causa ("foi justo?", "por que cortaram a verba?", "o governo cortou verba?") cai na frase fixa de tema proibido: o robô informa números e não avalia.
- As respostas são montadas pelo servidor, sem o LLM; não entram na memória da conversa.

### Limitação conhecida do portal: exercício e restos a pagar

A separação de cada pagamento em exercício e restos a pagar (`/despesas/empenhos-impactados`) nem sempre fecha com o valor do documento. Na coleta de conferência de 2026-12-16:

- **Estornos e cancelamentos** (valor negativo; 149 em 2025, R$ −27.737,38; 70 em 2026, R$ −26.849,81) não têm separação. Também ficam sem separação pagamentos sem grupo nem elemento (35 em 2025 e 26 em 2026). Por isso, em algumas categorias, o valor do exercício passa do total.
- **`158432264292026DR800029`** (elemento 37, R$ 938,11) volta com o exercício em dobro (R$ 1.876,22).
- **`158432264292025NS000625`** (R$ 3.414,28) volta com o exercício negativo (R$ −3.414,28).

A fala usa só o total (a soma dos documentos, com os estornos negativos), que bate com a consulta detalhada do portal. A separação fica no banco só para conferência e não é corrigida à mão.

**Pagamentos sem empenho ligado (`sem_empenho`, desde 2026-12-17).** Quando `/despesas/empenhos-impactados` volta vazio (HTTP 200, sem empenho), o pagamento é marcado com `sem_empenho = 1` no banco e a coleta semanal não consulta mais a separação dele; falha do portal continua pendente para a próxima coleta. Na marcação de 2026-12-17 (521 consultas, nenhuma separada, nenhuma falha), todos os pendentes eram desse tipo: sem grupo, sem elemento e com ação "Sem informação". Por isso **nenhum entra no total falado** (só no total bruto, que já bateu com o portal):

| UG | Ano | Sem empenho | Valor (bruto) | No total falado |
| --- | --- | ---: | ---: | --- |
| 158432 câmpus Inhumas | 2025 | 35 | R$ 32.163,12 | R$ 0,00 de R$ 2.749.325,25 (0,00%) |
| 158432 câmpus Inhumas | 2026 | 26 | R$ 18.858,21 | R$ 0,00 de R$ 2.982.926,53 (0,00%) |
| 158153 Reitoria | 2025 | 126 | R$ 2.910.386,58 | R$ 0,00 de R$ 68.713.709,40 (0,00%) |
| 158153 Reitoria | 2026 | 191 | R$ 7.280.930,25 | R$ 0,00 de R$ 84.174.153,08 (0,00%) |
| 158522 câmpus Anápolis | 2025 | 7 | R$ 4.461,75 | R$ 0,00 de R$ 3.208.778,32 (0,00%) |
| 158522 câmpus Anápolis | 2026 | 14 | R$ 113.961,76 | R$ 0,00 de R$ 3.537.071,74 (0,00%) |
| 158641 câmpus Goiânia Oeste | 2025 | 62 | R$ 88.400,20 | R$ 0,00 de R$ 2.224.279,21 (0,00%) |
| 158641 câmpus Goiânia Oeste | 2026 | 60 | R$ 164.952,66 | R$ 0,00 de R$ 2.545.363,14 (0,00%) |

### Pendências

1. Cadastrar a chave da API e gravar em `PEGASUS_TRANSPARENCIA_CHAVE` no `pegasus.env`.
2. `python -m scripts.coletar_transparencia --teste`: conferir o HTTP, se a UG 158432 traz os pagamentos de Inhumas e se grupos, elementos e espécies (anulações) vêm no formato esperado.
3. Primeira coleta (ano atual e anterior), revisão dos fornecedores e conferência de uma amostra das falas contra o portal.
4. Ouvir a pronúncia dos valores no Piper.
5. Ligar (`PEGASUS_TRANSPARENCIA=1` no `pegasus.env`, reiniciar a API) e ativar o timer semanal `pegasus-transparencia.timer`: **feito em 2026-12-16**, com a bateria de transparência rodada contra a API no ar.

## Isonomia entre câmpus

Desde 2026-12-17 o Pegasus não privilegia nenhum câmpus (`servidor/app/campi.py`; testes em `testes/test_isonomia.py`; bateria `dados/avaliacao/isonomia.toml`):

- Nenhum câmpus é o padrão. O câmpus de cada pergunta vem do nome dito, do menu de cursos em curso ou do câmpus da conversa; sem nenhum, o robô pergunta "De qual câmpus?" (1,3 s) e responde à pergunta pendente com o nome que vier.
- IFG: "O IFG tem 14 câmpus e cursos gratuitos. Sobre qual câmpus você quer saber?" (5,6 s no Piper; a frase foi pedida assim e ficou acima dos 5 s).
- Câmpus sem dados de cursos ou da base: "Ainda não tenho informações sobre o câmpus X." Os fatos da base de conhecimento sem nome de câmpus vieram das páginas de Inhumas e só respondem sobre Inhumas.
- Gastos: unidade sem dados ou IFG inteiro → o aviso de escopo, em ordem alfabética.
- Toda lista falada de unidades vai em ordem alfabética.
- Cursos ficam em `servidor/dados/cursos/` (`fatos_manuais.toml` prevalece sobre `fatos.toml`), um resumo curto (≤ 5 s, meta) e uma lista por nível (técnicos integrados, EJA, graduação, pós) por câmpus.

- Base de fatos (2026-12-17): todo fato revisado tem o câmpus a que se refere (`campus`, ou `"ifg"` para o instituto inteiro) e a busca filtra pelo câmpus da fala ou da conversa. "Câmpus" sem nome reconhecido ("a biblioteca do câmpus já tá aí"), ou pergunta sem câmpus cujos fatos são de um câmpus só → "De qual câmpus?". Câmpus local (2026-12-17, `PEGASUS_CAMPUS_LOCAL`): "aqui", "neste câmpus" e "o câmpus" numa pergunta sobre algo físico resolvem para o câmpus onde o robô está; "tem curso de Engenharia de Software aqui?" volta a responder.
- Voz (2026-12-17): os 14 nomes no vocabulário do Whisper e as variações ouvidas no dicionário de grafias; bateria em voz 177/208 → 191/210.

### Pendência: cursos dos outros 13 câmpus

A coleta do guia de cursos (cursos.ifg.edu.br) e das páginas dos câmpus (www.ifg.edu.br) parou em 2026-12-17 na proteção contra robôs ("Bot Detection" no guia; captcha da Radware no portal, depois de poucas páginas). Os microdados abertos da Plataforma Nilo Peçanha (PNP/MEC; licença e edição mais recente não conferidas, porque nem a página nem a API responderam ao coletor) também não deram: dadosabertos.mec.gov.br responde com o desafio da Cloudflare ("Just a moment…", `cf-mitigated: challenge`) e a API do dados.gov.br exige token de cadastro (2026-12-17). O coletor não contorna proteção. Caminhos: um token do dados.gov.br (cadastro gratuito; o download dos arquivos ainda pode passar pelo mesmo Cloudflare), liberação do User-Agent do projeto pela TI do IFG, uma exportação dos cursos pela Pró-Reitoria de Ensino ou conferência manual das páginas num navegador. Até lá, só Inhumas tem cursos (4 fatos aprovados em 2026-12-16) e os casos `isonomia_cursos` dos outros câmpus falham de propósito.

**Caminho escolhido (2026-12-17):** o responsável baixa os microdados da PNP e os põe em `servidor/dados/` (fora do Git), e avisa. Com o arquivo:

1. Conferir a licença e a edição (ano da PNP e ano-base) no próprio arquivo ou na página de origem, e registrar em `docs/licencas.md`.
2. Filtrar as unidades de ensino do IFG e os cursos ativos, por câmpus e nível (técnico integrado, EJA, graduação, pós).
3. Gerar `servidor/dados/cursos/fatos.toml` no formato de Inhumas: um resumo curto (meta ≤ 5 s no Piper) e uma lista por nível, por câmpus, com `url` e a edição da PNP. Sem dados pessoais (só nomes de cursos e unidades).
4. Os fatos de Inhumas em `fatos_manuais.toml` (aprovados em 2026-12-16) prevalecem; apontar as divergências entre a PNP e essa lista.
5. Aprovar em lote (`revisado = true`), rodar as baterias `isonomia` e `resumo_campus` (os casos `isonomia_cursos` devem passar) e medir os resumos novos no Piper.
