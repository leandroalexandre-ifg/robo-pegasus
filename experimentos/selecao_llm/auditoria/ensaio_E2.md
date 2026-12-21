# Ensaio E2: systemd-run com unidades de teste

Autoria: Leandro Alexandre Freitas.

**Situação final (3ª execução, 2026-12-21):** todos os itens das condicionantes foram verificados, inclusive o cancelamento antecipado. Ficam dois achados do systemd, sem correção, para o parecer. Consolidação em [`ensaios_E0_E2_consolidado.md`](ensaios_E0_E2_consolidado.md).

Data: 2026-12-21, servidor do NumbERS. Autorização do coordenador e do auditor, com condicionantes. Os commits do ensaio são:

| Commit | Conteúdo |
| --- | --- |
| `9c26391` | script `scripts/ensaio_e2.py` e o R8 (`encerrar_supervisao`) aceitando nomes, só com o prefixo de supervisão |
| `8bb3add` | retrato do servidor com os hashes das configurações |
| `0645d84` | correção do próprio ensaio |

Evidências em [`evidencias_ensaios/E2/`](evidencias_ensaios/E2/), com os hashes em `SHA256SUMS_E2`. No servidor, ficam em `$EXP/ensaios/E2/`.

## Resultado

- **2ª execução interrompida** pela condicionante 4: comportamento inesperado do systemd. Os dois achados afetam a guarda e o R8 reais (abaixo).
- O cenário de cancelamento antecipado não foi executado na 2ª execução; foi verificado na 3ª (abaixo).
- A produção não mudou.
- Todas as unidades de teste foram removidas pelos nomes exatos.
- Nenhuma ação no SciTech Ear além das verificações passivas já autorizadas: `is-active` das duas unidades, que deu `inactive`, e `nvidia-smi`.

| Item verificado | Resultado |
| --- | --- |
| Criação pelo `_transitoria` da janela | código 0, em 3 a 18 ms |
| `Restart=no` | confirmado |
| `--collect` | confirmado: `CollectMode=inactive-or-failed`, e as unidades somem depois de paradas |
| Diretório de trabalho | `$EXP/repo/experimentos/selecao_llm` (unidade e processo) |
| Interpretador absoluto | `ExecStart path=$EXP/venvs/base/bin/python`, igual ao `sys.executable` do processo |
| Import de `-m scripts…` | `scripts/janela.py` resolvido do clone experimental, não da produção |
| Variáveis | só `PEGASUS_EXP`, `PEGASUS_PRODUCAO` e `CUDA_VISIBLE_DEVICES=` (vazia) |
| cgroup real | `…/user@1003.service/app.slice/pegasus-sup-teste-<id>-vigia1.service`; o MainPID está dentro, e o caminho passa por `cgroup_da_unidade` |
| Timer de 60 s | `OnActiveUSec=1min`, mas **disparou aos 87,5 s** (achado 1) |
| Disparo natural | o serviço da guarda de teste rodou e gravou o marcador |
| R8 depois do disparo (`guarda_servico=False`) | **não confirmou**: `stop` com código 5 e `is-active` com código 4 (achado 2). A vigia parou mesmo assim. |
| Cancelamento antecipado | **verificado na 3ª execução**: guarda de 60 s cancelada aos 10 s pelo R8 do fluxo principal; nenhum disparo em 80 s; as 3 unidades descarregadas. O R8 também recebeu o código 5 e não confirmou (achado 2, agora nos dois caminhos) |
| Limpeza | as 3 unidades `not-found`; `list-units pegasus-sup-teste-<id>-*` vazio; nenhum processo de marcador |

## Execuções

1. **Execução 1** (`execucao1/`, id `4316af`): parou 3 s depois de começar, na conferência do cgroup da vigia de teste. A causa estava no próprio ensaio: ele usava `pids_das_unidades`, que ignora de propósito as unidades de supervisão (nunca autorizam processos na GPU) e por isso devolveu vazio. Nenhum dos critérios de interrupção da condicionante 4 ocorreu, a limpeza foi completa e a produção não mudou. A conferência foi corrigida (`0645d84`) e o ensaio repetido dentro da mesma autorização.
2. **Execução 2** (`execucao2/`, id `71665f`): parou nos achados abaixo.
3. **Execução 3** (`execucao3/`, id `bdd138`, commit `6fc5c02`): pedida pelo coordenador para finalizar a E2. Rodou só o cenário que faltava, o cancelamento antecipado, sem repetir o que já fora verificado e sem mudança na janela.
   - O R8 que não confirma é aceito só como o achado 2 já conhecido, e só se a conferência independente (`systemctl show`) mostrar as três unidades descarregadas. Qualquer outro estado interromperia.
   - Resultado:
     - o R8 recebeu o código 5 também com `guarda_servico=True`;
     - as três unidades ficaram `not-found`;
     - o marcador da guarda cancelada não apareceu em 80 s;
     - a limpeza foi completa;
     - código de saída 0.
   - Retratos: `antes3.txt` e `depois3.txt`, tirados em sessões SSH sem os nomes procurados, para evitar a contagem ambígua do achado 3. Os dois são idênticos ao `antes.txt`.

## Achados (não corrigidos; aguardam parecer)

**1. O timer de 60 s disparou aos 87,5 s.**
- O `systemd-run --on-active=60s` usa a precisão padrão do systemd, `AccuracySec=1min`, e pode atrasar o disparo em até 60 s.
- Na janela real, a guarda (o "homem morto") pode disparar até 1 min depois do prazo.
- Correção proposta: `--timer-property=AccuracySec=1s` na guarda.

**2. Depois do disparo, o R8 não confirma a parada.**
- Depois de disparar, o timer transitório é descarregado e passa a `not-found`. No systemd 255, `systemctl stop` de uma unidade descarregada sai com o código 5, e `is-active` de unidades inexistentes sai com o código 4: imprime `inactive`, mas o código é 4, não 3 (`is_active_removida.txt`).
- A janela só aceita os códigos 0 e 3 em `estados_individuais` e trata qualquer outro como estado ilegível. O R8 chamado pela guarda real (`guarda_servico=False`) daria **sempre** "supervisão não confirmada parada", com alerta e bloqueio da próxima janela, mesmo com tudo parado.
- O mesmo vale para qualquer unidade transitória com `--collect` conferida depois de parar, inclusive as experimentais (`pegasus-exp-*`) na restauração.
- O defeito é seguro (bloqueia em vez de liberar), mas impede o funcionamento normal.
- Correção proposta: conferir as unidades de teste e de supervisão por `systemctl show -p LoadState,ActiveState`, com `not-found`/`inactive` contando como parada; aceitar o código 5 do `stop` só quando a conferência seguinte mostrar a unidade descarregada. As unidades da produção, que nunca são descarregadas, continuam com a regra atual. Para isso, testes reproduzindo os códigos 4 e 5 e uma nova execução da E2 (que inclui o cancelamento).

**3. A contagem de processos remanescentes no `estado_servidor.sh` se conta a si mesma.**
- A procura pelos argumentos dos processos conta também o comando que a contém, quando esse comando cita os nomes procurados.
- Isso aconteceu no `antes2.txt` e no `depois2_contagem_ambigua.txt`, preservados.
- O retrato `depois2.txt`, tirado numa sessão separada, dá 0, assim como a consulta direta (0 unidades `pegasus-sup-*`/`pegasus-exp-*` e 0 processos de marcador).
- Correção proposta: contar pelas unidades e pelos cgroups, não pelos argumentos.

## Estado da produção

O retrato vem do `scripts/estado_servidor.sh`. O `antes.txt`, o `depois1.txt` e o `depois2.txt` são idênticos, fora a data e o commit do clone experimental:

- `pegasus-llm` (MainPID 2828499), `pegasus-api` (2934072) e `pegasus-busca` (2816844): `active/running`, `NRestarts=0`, com o mesmo instante de ativação.
- 5090: só os processos 2828858 (15.196 MiB) e 2934072 (2.402 MiB), os mesmos da E0 e da E1.
- Produção em `05558ce`, com 0 alterações e o freeze `0c9707c2b17ebefa`.
- Hashes das configurações: `pegasus.env` `9a5d9888…`, `llm.env` (→ `qwen3.5-9b.env`) `4bfdfbea…`, `searxng.env` `e6a9c849…`, e as unidades `pegasus-*` em `~/.config/systemd/user`, todos iguais antes e depois.
- A API respondeu HTTP 200 em `/status`.
- Nenhuma unidade `pegasus-exp-*` ou `pegasus-sup-*` e nenhum processo experimental ao final.
- O alerta do R8 de teste foi gravado só em `execucao2/exp/ALERTA`, no diretório do ensaio. Nenhum estado, trava ou alerta de uma janela real foi tocado: `$EXP/janela_estado.json` não existe.

## Comandos executados

- Retratos: `bash scripts/estado_servidor.sh` antes e depois de cada execução.
- Ensaio: `env CUDA_VISIBLE_DEVICES= $EXP/venvs/base/bin/python -m scripts.ensaio_e2 executar --saida $EXP/ensaios/E2/execucao{1,2}`, a partir de `$EXP/repo/experimentos/selecao_llm`. A lista completa de comandos do systemd de cada execução está em `resultado.json` (`comandos`). Cada execução fez:
  - `list-units` de `pegasus-sup-*` e `pegasus-exp-*`;
  - a verificação de exclusividade;
  - `systemd-run` das unidades de teste;
  - `systemctl show` das propriedades e `systemctl stop` só pelos nomes exatos, no R8 de teste e na limpeza;
  - `list-units pegasus-sup-teste-<id>-*` e `pgrep` dos marcadores.
- Depois: `systemctl --user is-active` dos dois nomes de teste já removidos, para registrar o código 4.

## Revisão do modelo (condicionante 6)

Nada mudou. A revisão carregada na produção continua **não comprovada**. Ninguém reiniciou o modelo nem usou `--aceitar-revisao-nao-comprovada`. A proposta aprovada (snapshot com o commit no caminho, com os hashes e a identificação dos artefatos registrados) será aplicada quando houver uma subida experimental autorizada.
