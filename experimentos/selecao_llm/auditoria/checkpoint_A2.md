# Ponto de controle A2: relatório para auditoria

- **Data:** 2026-12-20.
- **Branch:** `experimentos/selecao-llm`, sem merge na `main`.
- **Base:** A1 aprovado (`0c01124`).
- **Commits do A2:** `63645ba`, `10de2e8`, `8c80b9d`, `a006855`, `7224f3d`, `838260d` e o commit deste relatório.
- **Estado:** **A2 concluído, com duas pendências que dependem de pessoas** (A2.7, revisão dos casos e imagens da F1; A2.8, escrita e selo da bateria V). **Aguardando o parecer do auditor e a autorização expressa do coordenador.** O B não foi iniciado.
- **Restrições cumpridas:**
  - nenhum uso da GPU;
  - nenhum modelo baixado;
  - nenhum benchmark;
  - a produção não foi parada nem alterada (checkout, dependências, configuração e serviços);
  - nada foi feito no SciTech Ear: no A2, nem o `systemctl is-active` das unidades dele foi executado, porque os scripts só foram exercitados com dublês. O `nvidia-smi` foi usado só para ler a lista de processos, antes e depois dos testes.

## 1. Resumo

1. **Instrumentação (A2.1):** com `PEGASUS_INSTRUMENTACAO=1` (desligada por padrão), cada turno grava `execucao`:
   - o caminho principal;
   - os componentes, com resultado e tempo;
   - cada chamada ao LLM, com finalidade, TTFT, duração, tokens, tokens em cache, `finish_reason` e resultado;
   - o resultado do turno: origem do texto, modificações e falha total ou parcial;
   - os indicadores `sem_chamada_llm` e `so_auxiliares`.

   Também entram o tipo `previa_cancelada` e os tempos `intermediario_audio`, `intermediario_envio` e `confirmacao`. Com a chave desligada, o registro fica igual ao da produção (teste dedicado).
2. **Proteção (A2.2 e A2.3):**
   - `verificar_exclusividade` segue o E2, §4.2;
   - a janela R0–R8 tem trava de restauração. O R6 verifica a exclusividade antes da subida e de novo depois dela, não tenta outra vez sozinho e não liga o que estava desligado no R0;
   - a guarda e a vigia rodam como `pegasus-sup-*`;
   - o R5 para só as unidades `pegasus-exp-*`.
3. **Medição (A2.4 e A2.5):** coletor de GPU, processos e `/metrics`; bateria isolada com o prompt e as ferramentas reais; dublê das ferramentas; chegadas aleatórias no `carga`; cegamento; validação, triagem e selo das baterias.
4. **Ambiente (A2.6):**
   - venv isolado em `/data`, com o freeze **idêntico** ao da produção;
   - download de 5,41 GB, abaixo do limite de 8 GB;
   - `vllm 0.33.0` e `torch 2.14.0+cu130` importam sem nenhuma GPU visível.
5. **Testes:**
   - servidor: **1.632 passam** (eram 1.590 antes do A2, então são 42 novos);
   - experimentos: **60 passam**;
   - `ruff check` e `ruff format --check` limpos nas duas pastas;
   - a lista de processos na GPU foi a mesma antes e depois de cada rodada.

## 2. Commits

| Commit | Conteúdo |
| --- | --- |
| `63645ba` | Instrumentação: `pipeline/execucao.py`, chamadas por `ContextVar`, componentes no `turno`, `previa_cancelada` e tempos na `sessao`, campo `execucao` no registro; testes |
| `10de2e8` | Ajustes nos testes da instrumentação e formatação |
| `8c80b9d` | Dublê das ferramentas (`ferramentas/duble.py`, ativado pelo `rede.cliente()`); `carga.py` com pausas uniformes ou exponenciais, `--semente` e `--sem-gpu`; testes |
| `a006855` | `exclusividade.py`, `janela.py`, `coletor.py`, `bateria_isolada.py`, `cego.py`, `baterias.py`; `datasets/f1.toml`, `estratos.toml`, `configuracoes/condicoes.toml`; testes |
| `7224f3d` | Correção de um teste do cegamento (a resposta falsa continha o nome da configuração) e formatação |
| `838260d` | Emoção inválida como falha parcial; E2 atualizado (dublê dentro do processo); instruções da bateria V |

## 3. Resultados dos testes

Comando, no clone experimental, só na CPU:

```bash
env CUDA_VISIBLE_DEVICES= HF_HUB_OFFLINE=1 HF_HOME=$EXP/cache/hf XDG_STATE_HOME=$EXP/estado \
    XDG_CACHE_HOME=$EXP/cache/xdg TMPDIR=$EXP/tmp PEGASUS_EXP=$EXP/tmp/exp-falso \
    PEGASUS_PRODUCAO=$EXP/tmp/producao-falsa $EXP/venvs/base/bin/python -m pytest -q -p no:cacheprovider
```

| Pasta | Resultado (commit `838260d`) | Lint |
| --- | --- | --- |
| `servidor/` | 1632 passed em 88,55 s | `ruff check`: sem apontamentos; `ruff format --check`: 116 arquivos formatados |
| `experimentos/selecao_llm/` | 60 passed em 0,33 s | `ruff check`: sem apontamentos; `ruff format --check`: 20 arquivos formatados |

O que os testes novos cobrem:

- **Instrumentação** (`servidor/testes/test_execucao.py` e o fim de `test_main.py`):
  - unidades da `Execucao`;
  - cada finalidade de chamada (resposta, segunda rodada, visão, emoção, extração);
  - caminhos: identidade com emoção fixa, texto do servidor com a emoção do LLM, palavrão, conversa livre;
  - corte de frases, que só conta se a geração foi interrompida;
  - filtro de saída;
  - falhas parciais: emoção com erro, atrasada ou inválida, e ferramenta com erro;
  - falha total;
  - espera intermediária;
  - `previa_cancelada`, `interrompido` e confirmação;
  - instrumentação desligada sem nenhuma mudança no registro.
- **Exclusividade** (`test_exclusividade.py`):
  - `active`, `activating`, `deactivating`, `reloading`, `refreshing` e `failed` dão CONFLITO;
  - saída vazia, saída com uma linha só ou estado desconhecido dão INCONCLUSIVO;
  - timeout em cada uma das três consultas dá INCONCLUSIVO;
  - sem a 5090 na listagem, INCONCLUSIVO;
  - processo alheio na 5090 dá CONFLITO; processo em outra GPU não conta;
  - sem os PIDs do Pegasus, INCONCLUSIVO;
  - CONFLITO prevalece sobre INCONCLUSIVO.
- **Janela** (`test_janela.py`), com um sistema simulado de processos e unidades:
  - a ordem completa: guarda antes de desligar, R5 antes do R6, supervisão parada só depois da restauração e do R7;
  - conflito antes da janela não desliga a produção;
  - interrupção no meio passa por R5 e R6;
  - R6 com CONFLITO ou INCONCLUSIVO não sobe e grava o aviso;
  - conflito na janela mantém a produção desligada;
  - conflito logo depois da subida chama o `pegasus-desligar`;
  - sem subida quando a inferência não sai da GPU ou quando o `llm.env` mudou;
  - sem subida do que estava desligado no R0;
  - um segundo caminho de restauração (trap e guarda juntos) não liga de novo;
  - LLM que não fica ativo gera aviso;
  - a vigia cancela uma vez e não insiste;
  - a vigia, depois da restauração, desliga o Pegasus;
  - unidade fora dos prefixos é recusada (inclusive `scitechear-*`);
  - o R5 para só `pegasus-exp-*`;
  - o R0 grava hashes sem ler o conteúdo dos arquivos.
- **Coletor:** linha do `nvidia-smi` só da 5090, parser Prometheus com rótulos, energia pelo trapézio com repouso, lacuna acima de 1 s e invalidação acima de 1%, picos por PID.
- **Bateria isolada** (servidor falso com `httpx.MockTransport`):
  - pedido com o prompt e as ferramentas reais;
  - DADOS EXTERNOS;
  - retorno de ferramenta injetado, sem ferramentas na segunda requisição;
  - saída estruturada;
  - seeds e repetições;
  - geração da condição B;
  - chamadas extraídas pelo parser e chamada que escapou para o texto (`<function=`);
  - erro HTTP;
  - saída degenerada e critérios da F1.
- **Baterias e cegamento:**
  - erros de formato e quase duplicados;
  - contagens por estrato;
  - triagem reprodutível com a semente 7;
  - estratos que somam os totais do E2 e tamanhos da triagem (I2 40, I3 60, I4 40, I5 20, I6 40);
  - selo;
  - a F1 passa na validação; só faltam as imagens;
  - o cegamento não deixa marca da configuração e a chave é completa.
- **Dublê e carga** (`servidor/testes/test_duble.py`): resposta gravada, 599 sem gravação, gravador, ativação pela variável e pausas reprodutíveis.

## 4. Evidências de isolamento

Medidas no servidor em 2026-12-20, depois do último commit de código:

| Verificação | Resultado |
| --- | --- |
| Checkout da produção | `05558ce` (main), `git status --porcelain` vazio |
| `git worktree list` da produção | uma entrada só (a própria produção) |
| Freeze do `.venv` da produção antes (registrado) | sha256 `0c9707c2b17ebefafc7fa3ba2d5d0d91b4533f579c85b17b74c69fafaf1295e9` |
| Freeze do `.venv` da produção depois | o mesmo sha256 |
| Freeze do venv isolado `$EXP/venvs/base` | o mesmo sha256; `diff` sem diferenças (223 pacotes) |
| Python do venv isolado | `/usr/bin/python3.12` (do sistema; sem download de Python, `UV_PYTHON_DOWNLOADS=never`) |
| Importação sem GPU | `torch 2.14.0+cu130`, CUDA 13.0, `device_count() = 0`; `vllm 0.33.0` |
| Download | estimado em 5,16 GB pela API do PyPI; medido em ≤ 5.412 MB pelo `rx_bytes` da interface (limite superior, inclui o resto do tráfego) |
| Ocupação em `/data` | `$EXP` = 21 GB (venv 11 GB e cache do uv 11 GB, com arquivos em comum); `/data` com 396 GB livres |
| Permissões | `$EXP` com modo 700 e `umask 077` |
| Processos na 5090, antes e depois de cada rodada de testes | os mesmos: PID 2828858 (vLLM da produção, 15.196 MiB) e PID 2934072 (API, 2.402 MiB) |
| Serviços da produção | `pegasus-llm`, `pegasus-api` e `pegasus-busca` ativos o tempo todo; nenhuma unidade `pegasus-exp-*` ou `pegasus-sup-*` criada |
| Estado e caches dos testes | `XDG_STATE_HOME`, `XDG_CACHE_HOME`, `HF_HOME` e `TMPDIR` dentro de `$EXP`; `PEGASUS_EXP` e `PEGASUS_PRODUCAO` apontando para pastas falsas; `HF_HUB_OFFLINE=1` |
| SciTech Ear | nenhum comando, nenhuma leitura, nenhuma busca nas pastas dele |

**Clone em vez de `git worktree`:** a autorização pede "um worktree experimental separado da produção". O `git worktree add` grava metadados no `.git` do checkout de produção (`.git/worktrees/`). Para não escrever nada ali, a cópia de trabalho experimental é um **clone separado** do branch em `$EXP/repo`. O efeito é o mesmo (cópia de trabalho isolada), sem tocar na produção.

## 5. Matriz de rastreabilidade (plano operacional, §2.1)

| # | Tarefa | Entrega | Critério | Situação |
| --- | --- | --- | --- | --- |
| A2.1 | Instrumentação do turno (E2, §7.1) | `servidor/app/pipeline/execucao.py`; `llm.py`, `turno.py`, `sessao.py`, `registro.py`, `config.py`; `testes/test_execucao.py`, `test_main.py` | testes por caminho, falha e evento; suíte inteira passando; sem efeito na produção | **concluída.** A validação empírica com a API experimental fica para o B (E2, §7.1); o desenho depende da AU9 |
| A2.2 | `verificar_exclusividade` (E2, §4.2) | `scripts/exclusividade.py`, `testes/test_exclusividade.py` | todos os estados, timeout, erro, UUID ausente, processo alheio; LIVRE só com `inactive` nas duas unidades e sem PID alheio | **concluída** |
| A2.3 | Janela R0–R8, `pegasus-exp-*` e `pegasus-sup-*`, `trap` e guarda | `scripts/janela.py`, `testes/test_janela.py` | cada caminho do R6 (LIVRE, CONFLITO, INCONCLUSIVO, conflito depois da subida); nenhuma execução real | **concluída**, só com dublês |
| A2.4 | Vigia; coletor de `nvidia-smi` a 5 Hz e de `/metrics` a 1 Hz | `janela.passo_vigia`, `scripts/coletor.py`, testes | testes com dados simulados | **concluída** |
| A2.5 | `bateria_isolada.py`, dublê, `carga`, `cego.py` | `scripts/bateria_isolada.py`, `servidor/app/ferramentas/duble.py`, `servidor/scripts/carga.py`, `scripts/cego.py`, testes | testes contra um servidor falso compatível com a API do OpenAI | **concluída** |
| A2.6 | Venv isolado (E2, §4.1) | `$EXP/venvs/base` | `uv pip sync` a partir do freeze da produção; importação com as versões da produção; `.venv` da produção intacto | **concluída** (§4) |
| A2.7 | Casos da F1 | `datasets/f1.toml` (21 casos: 9 de texto e 1 de determinismo repetido 5 vezes, 5 de ferramenta, 3 de visão, 3 de JSON) | revisados por 2 pessoas; imagens encenadas autorizadas | **rascunho pronto; pendente:** revisão por 2 pessoas e as 3 imagens (AU8). Sem as imagens, a validação aponta só "imagem ausente" e os casos de visão não rodam |
| A2.8 | Bateria V escrita e selada (E2, §6.2) | `datasets/bateria_V_instrucoes.md` e `baterias.py selar` | sha256 e contagens no Git | **pendente com o coordenador.** O Claude não escreve nem vê os casos (quem ajusta os modelos não pode vê-los). O selo vai para `auditoria/selo_bateria_V.json` num commit do coordenador |
| A2.9 | Relatório A2 | este arquivo | entregue ao auditor | **concluída** |

**Determinações do 3º parecer aplicadas no código:**

| Determinação | Onde |
| --- | --- |
| R6 só depois de uma nova verificação, em qualquer caminho (fim, trap, guarda, vigia) | `janela.restaurar`, chamado por todos os caminhos |
| Sem LIVRE: produção desligada, aviso, sem nova tentativa | `restaurar` → `NAO_RESTAURADA` e `avisar`; a vigia não repete (`ja_cancelado`) |
| Verificação de novo depois da subida; com conflito, `pegasus-desligar` | `restaurar` → `DESLIGADA_POR_CONFLITO` |
| INCONCLUSIVO é impedimento | `verificar_exclusividade` e `restaurar` |
| Memória livre nunca autoriza coexistência | a memória não entra em `verificar_exclusividade` |
| Supervisão separada da inferência; a supervisão só para no R8 | prefixos em `comum.py`; R5 = `stop pegasus-exp-*`; R8 para `pegasus-sup-guarda(.timer)` e `pegasus-sup-vigia` |
| Venv isolado | §4 |

## 6. Mudanças em relação ao E2 e ao plano

1. **Dublê dentro do processo, no lugar da porta 8112** (E2, §4.1, já atualizado).
   - Só a busca tem URL configurável; clima e Wikipédia têm URL fixa no código.
   - O dublê é um transporte httpx instalado pelo `rede.cliente()` quando `PEGASUS_DUBLE_FERRAMENTAS` aponta para um arquivo de gravações.
   - Assim, deixa de existir a unidade `pegasus-exp-duble`.
2. **Clone em vez de worktree** (§4).
3. **I1 em `estratos.toml`:** 120 casos de texto, 80 informais e 40 com erros típicos do Whisper, como no E2 (§6, tabela das baterias). O estrato `voz_real` fica à parte, como diz o E2: roda pela bateria em voz (`scripts/bateria_wav.py`) e depende da AU8. Não se trata de mudança no protocolo, só do registro de como o arquivo o representa.
4. **Emoção inválida é falha parcial.** Antes, só erro, timeout, atraso e cancelamento contavam.

## 7. Limitações identificadas

1. **Nada foi executado de verdade.** A janela, a vigia, a guarda, o coletor e a bateria isolada foram testados só com dublês. Ficam para o ensaio do B:
   - o comportamento real do `systemd-run --user` (nome do timer da guarda, `--collect`, `EnvironmentFile`);
   - a taxa efetiva do `nvidia-smi -lms 200` com carga;
   - os nomes das métricas do `/metrics` no vLLM 0.33. Métrica ausente simplesmente não aparece no registro, então os nomes precisam ser conferidos na primeira subida;
   - os tempos de espera (60 s para sair da GPU, 15 min para ligar).
2. **"Só auxiliares" quase não ocorre no código atual.** Quase toda resposta fixa tem emoção fixa (`regras.EMOCAO_FIXA`) e não chama o LLM. O indicador existe e foi testado, mas a contagem esperada nas baterias é pequena.
3. **Tokens e chamada no texto.** Os tokens vêm do `usage` do vLLM, depois do parser. `chamada_no_texto` é uma heurística por marcas (`<function=`, `<tool_call>`, `[TOOL_CALLS]`…) e serve só de sinal: a classificação entre falha do modelo, do parser ou do template continua humana (E2, §6).
4. **Ativação com tipo padrão.** O registro da saudação de ativação já tem tipo próprio (`ativacao`), mas a `execucao` dentro dele é montada com o tipo padrão `turno`. A análise separa pelo tipo do registro, não pelo campo da execução.
5. **Aviso ao coordenador** só pelo journal da unidade de supervisão e pelo arquivo `$EXP/ALERTA`. Não há notificação ativa; com operador presente, ele avisa diretamente, como prevê o E2.
6. **Venv único.** O venv base é idêntico ao da produção (vLLM 0.33). Se algum candidato do B precisar de outra versão do vLLM ou de outro kernel, será preciso outro venv, com outra autorização de download.
7. **F1 incompleta para visão:** faltam as imagens (AU8) e a revisão dos 21 casos por 2 pessoas.
8. **Baterias completas** (940 casos de I1 a I6) ainda não foram escritas. Pelo plano, precisam estar prontas antes do C, não do B.
9. **Testes só no servidor.** No Mac a suíte não roda (dependência CUDA sem wheel para macOS). Todas as rodadas foram feitas no clone experimental, só na CPU.

## 8. Pendências para o B (dependem de autorização)

- Parecer do auditor sobre este relatório e autorização expressa do coordenador (AU4 em diante).
- AU8: as 3 imagens encenadas da F1. Revisão da F1 por 2 pessoas.
- Selo da bateria V pelo coordenador (A2.8).
- AU9: aprovação do desenho da instrumentação.
- Download dos 3 modelos novos para `$EXP/modelos/` (9B NVFP4, Qwen3.6 35B-A3B, S5-nano), só depois da autorização do B.
