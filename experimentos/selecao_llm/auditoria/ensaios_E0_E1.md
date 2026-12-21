# Ensaios E0 e E1 (E2 interrompida antes do início)

Autoria: Leandro Alexandre Freitas.

Data: 2026-12-21, servidor do NumbERS. Autorização do coordenador: só E0, E1 e E2, em sequência, com a produção no ar. Código no branch `experimentos/selecao-llm`: `7f0adfc`. Evidências em [`evidencias_ensaios/`](evidencias_ensaios/), com os hashes em `SHA256SUMS`. No servidor, ficam em `$EXP/ensaios/`, inclusive os três `.jsonl` brutos da E1, que não foram versionados.

## Resultado

| Ensaio | Situação | Resultado |
| --- | --- | --- |
| E0 | concluído | **LIVRE** nas 3 execuções, igual à leitura manual. A revisão carregada **não é comprovável**, e a limitação fica registrada. |
| E1 | concluído | Coleta íntegra: nenhuma amostra perdida, nenhum erro, sem impacto observado. A análise, porém, acusou um defeito **inesperado**: falsas lacunas no `/metrics`. |
| E2 | **não iniciado** | Interrompido pela condição 8 (comportamento inesperado na E1). Aguarda decisão. |

E3 e E4 não foram tocados. Não houve desligamento, nenhum modelo foi iniciado e nada foi para a `main`.

## Estado do servidor

O retrato vem do `scripts/estado_servidor.sh`, só leitura, tirado antes e depois de cada ensaio. O "depois" ficou **idêntico** ao "antes", fora a data, nos dois ensaios:

- `pegasus-llm` (MainPID 2828499), `pegasus-api` (2934072) e `pegasus-busca` (2816844): todos `active/running`, com `NRestarts=0` e o mesmo instante de ativação. Ou seja, nenhum reinício.
- Unidades `pegasus-exp-*` e `pegasus-sup-*`: 0.
- 5090: 17.613 de 32.607 MiB. Os processos foram só os do Pegasus, os mesmos o tempo todo: EngineCore 2828858 com 15.196 MiB e a API 2934072 com 2.402 MiB.
- Produção: `05558ce`, 0 alterações no checkout, freeze `0c9707c2b17ebefa` (o mesmo de antes), `pegasus.env` com o hash `9a5d9888afdf794d` e `llm.env` apontando para `qwen3.5-9b.env`. A API respondeu 200 em `/status`.
- Ao final, nenhum processo do coletor nem `nvidia-smi` remanescente.

## E0: exclusividade e revisão

- O `python -m scripts.exclusividade --modo inicio` foi executado 3 vezes, só na CPU. Deu `LIVRE` (código 0) nas três, com saídas byte a byte iguais.
- Leitura manual:
  - `systemctl --user is-active scitechear-api scitechear-worker` → `inactive`, `inactive`, código 3;
  - `nvidia-smi` → os mesmos 2 PIDs.
- Os dois PIDs foram reconhecidos pelos cgroups reais, `…/user@1003.service/app.slice/pegasus-{llm,api}.service`. O `app.slice` intermediário passou pela validação, o que confirma o formato que os testes só simulavam.
- Nenhuma outra ação no SciTech Ear.

**Revisão do modelo (condição 5): não comprovada.**

- O log do `pegasus-llm` da subida de 2026-12-16 11:00, a do processo em execução, mostra:
  - `model='RedHatAI/Qwen3.5-9B-FP8-dynamic'`;
  - `revision=main`, uma referência e não um commit.
- O cache da produção tem **dois** snapshots: `790f0576…` e `b7b02b9b…`.
- `refs/main` aponta para `b7b02b9b0e128b5961be3226ce85d71cd52a94a7` desde 2026-12-07, antes da subida. É evidência indireta de que a revisão carregada foi a `b7b02b9b`, mas nada no log nem no processo registra o commit.
- Isso é o que a janela trata como revisão não comprovada: ela pararia antes de desligar a produção. A opção `--aceitar-revisao-nao-comprovada` **não foi usada**; a decisão fica com o coordenador e o auditor.

## E1: coletor real, sem carga

O comando foi `python -m scripts.coletor --duracao-s 120 --processos-hz 5 --metrics http://127.0.0.1:8101/metrics`, com o `/metrics` do vLLM da produção (só leitura). A pasta era nova e o manifesto foi criado com escrita exclusiva (coleta `c820ccd8cd83`).

| Fonte | Amostras | Erros | Intervalo mín./mediana/máx. (s) | Frequência efetiva |
| --- | --- | --- | --- | --- |
| GPU (5 Hz) | 599 | 0 | 0,163 / 0,200 / 0,202 | 4,99 Hz |
| Processos (5 Hz) | 599 | 0 | 0,158 / 0,200 / 0,204 | 4,99 Hz |
| `/metrics` (1 Hz) | 120 | 0 (todas HTTP 200) | 0,964 / 1,001 / 1,003 | 1,00 Hz |

Na GPU, a memória ficou constante em 17.613 MiB e o uso em 0% durante toda a coleta. A potência ficou entre 4,7 e 55,2 W (mediana 5,8 W) e a temperatura entre 33 e 35 °C. O conjunto de PIDs foi um só do início ao fim.

**Impacto observado:**
- O coletor gastou 1,7 s de usuário e 5,4 s de sistema em 120 s (5% de um núcleo), com 39 MB de memória residente.
- A latência de `/status` da API foi de 0,7 a 1,0 ms antes e de 0,7 a 1,0 ms durante a coleta, com 12 amostras a cada 10 s.
- Nenhum reinício e nenhuma mudança na GPU.

**Comportamento inesperado:**
- O `resumo.json` deu ao `/metrics` 112 s de "lacunas internas" (93%) e `valida: false`. Não houve perda nenhuma.
- A causa: `integridade()` conta como lacuna todo intervalo acima de `LACUNA_S` = 1,0 s, e numa fonte de 1 Hz 112 dos 119 intervalos passam de 1,0 s por poucos milissegundos.
- O protocolo (E2, §15) define "lacuna acima de 1 s" para a potência a 5 Hz e não fixa a regra do `/metrics`.
- GPU e processos não são afetados: nenhum intervalo passou de 0,21 s.

Pela condição 8, interrompi aqui. A E2 não foi iniciada e o código **não foi alterado**, porque a correção mexe na regra de lacunas.

## Proposta para decisão

1. **Regra de lacunas por fonte.** Proposta: lacuna é o intervalo acima de 1 s nas fontes de 5 Hz, como está, e acima de 2 s (duas vezes o período) no `/metrics` de 1 Hz. A regra da energia não muda. Na E1, essa regra daria 0 lacuna nas três fontes. A correção virá com um teste reproduzindo a sequência real de intervalos, que está no `metrics.jsonl` da E1.
2. **Revisão do modelo:** registrar a limitação. Daqui para a frente, qualquer subida experimental passa o snapshot (caminho com o commit) em vez do nome do repositório, o que torna a revisão comprovável pelo próprio log. A produção atual continua sem comprovação até a decisão.
3. **Retomar a E2**, como já autorizada, depois da decisão sobre o item 1.

## Adendo: correção da análise de lacunas (parecer dos ensaios)

Parecer recebido:

- aprovados: exclusividade, cgroups e coletor;
- satisfatório: sobrecarga;
- **análise temporal: requer correção**;
- revisão do modelo: pendente;
- E2: aprovada com condicionantes;
- E3 e E4: bloqueados.

Correção feita em `de779e2`:
- O limite de lacuna passa a depender da frequência nominal de cada fonte (`limite_de_lacuna`):
  - 1 s nas fontes de 5 Hz (GPU, e processos com `--processos-hz 5`), sem mudança em relação à E2 §15.1;
  - dois períodos nas fontes de 1 Hz (`/metrics`, e processos no modo padrão, que tinham o mesmo defeito).
- A regra da energia não muda.
- O resumo registra o limite usado (`limite_lacuna_s`) e recusa um manifesto sem a frequência de processos.
- Testes novos:
  - instantes reais do `/metrics` da E1 (`testes/dados/e1_metrics_instantes.json`), que reproduzem o defeito com o limite antigo e dão 0 lacuna com o novo;
  - perda real a 1 Hz (3 s) continua lacuna e invalida a coleta;
  - resumo com o limite de cada fonte;
  - manifesto sem a frequência.
- 207 testes passaram, ruff limpo e a GPU ficou igual antes e depois.

Reanálise dos brutos da E1, sem nova coleta (`evidencias_ensaios/E1/resumo_corrigido.json`): GPU, processos e `/metrics` com 0 lacuna e válidos. Os brutos conferem com o `SHA256SUMS`.
