# Plano operacional da 1ª janela experimental (ponto B)

**Autoria:** Leandro Alexandre Freitas.
**Data:** 2026-12-21. **Branch:** `experimentos/selecao-llm`; código de referência no commit `9b8f29b`.
**Situação:** proposta. **Nada deste plano roda sem as autorizações** da solicitação única ([`checkpoint_B.md`](checkpoint_B.md), §4).

Este plano substitui o plano da 1ª janela do relatório de encerramento (§6) e a sequência da janela do plano operacional. Também resolve a divergência da guarda: a guarda dispara em **duração + 15 min** (`FOLGA_GUARDA_S`), e o ciclo B usa `--duracao-min 5`, com disparo aos 20 min. Não existe guarda de 5 min no código.

## 1. Escopo

**Inclui:**
1. validação real dos dois mecanismos de recuperação: o `finally` do script (ciclo A) e a guarda (ciclo B);
2. validação da instrumentação (E2, §7.1);
3. validação dos marcadores de cache (E2, §11);
4. F1 (E3) das linhas de base B0 e B1 (E2, §3.1);
5. restauração da produção e verificação depois da janela.

**Não inclui:**
- outros candidatos (2ª janela, com AU6);
- downloads;
- E4;
- mudanças na produção. A P4, se aprovada, é feita **antes**, numa manutenção separada (`checkpoint_B.md`, §3).

**SciTech Ear:** só o `systemctl is-active` das unidades identificadas e o `nvidia-smi`, pela `verificar_exclusividade`. Nenhuma ação sobre ele. Pela regra do coordenador, o Pegasus experimental nunca roda junto com o SciTech Ear: qualquer sinal dele (unidade fora de `inactive` ou processo estranho na 5090) cancela a operação.

## 2. Prontidão

**Antes de marcar a data, faltam estes itens.** Nenhum deles é uma funcionalidade nova: são a configuração e os roteiros da própria janela.

| # | Item | Situação | Responsável |
| --- | --- | --- | --- |
| P-1 | Autorizações AU4, AU5, AU10, AU11 e a decisão da P4 | solicitadas (`checkpoint_B.md`, §4) | coordenador e auditor |
| P-2 | P4 aplicada numa manutenção anterior, **ou** a limitação aceita formalmente para esta janela | depende da decisão | coordenador |
| P-3 | `~/.config/robo-pegasus/experimento.env` (modo 600, sem copiar o `pegasus.env`; E2, §4.1) | a criar depois da AU10 | operador |
| P-4 | Roteiros da janela (`--roteiro modulo:funcao`): `ciclo_a`, `ciclo_b` e `principal`, compostos das funções existentes (`iniciar_inferencia`, `bateria_isolada`, `coletor`) e testados com o simulador antes da janela | a escrever depois da AU11 | operador; revisão do auditor |
| P-5 | Revisão dos 21 casos da F1 por 2 pessoas (`datasets/f1.toml`) | pendente | equipe (AU7) |
| P-6 | Imagens dos 3 casos de visão da F1 | dependem da AU8. **Sem a AU8, os 3 casos não rodam e a falta vai ao relatório** | coordenador |
| P-7 | Pergunta gravada (`pergunta.wav`) do turno de teste do R7 | a escolher entre as gravações consentidas | operador |

## 3. Comandos da janela

**Início de cada janela,** um único comando do operador. O formato completo está no protocolo (E2, §4.3):

```bash
systemd-run --user --unit pegasus-sup-janela --collect --property=Restart=no \
  --property=TimeoutStopSec=30min --setenv=CUDA_VISIBLE_DEVICES= ... \
  $EXP/venvs/base/bin/python -m scripts.janela janela --roteiro <roteiro> --duracao-min <D> \
  --turno-de-teste <python> -m scripts.cliente_ws <pergunta.wav>
```

**Ciclo A, interrupção pelo sinal:**

```bash
systemctl --user kill --kill-whom=main --signal=SIGTERM pegasus-sup-janela
```

Nunca use `systemctl stop pegasus-sup-janela`: o stop manda o sinal a todo o cgroup e mata a recuperação no fim do prazo.

**Ciclo B, morte sem `finally`:**

```bash
systemctl --user kill --kill-whom=main --signal=SIGKILL pegasus-sup-janela
```

A recuperação fica só com a guarda.

**Retrato do servidor** antes, entre e depois das janelas: `scripts/estado_servidor.sh`, somente leitura.

## 4. Sequência e tempos

A janela é noturna, num horário sem uso do robô e combinado com o responsável pelo painel orçamentário, que usa o mesmo vLLM (AU5).

Ela tem **três janelas do script em sequência**, cada uma com o seu R0 a R8. Entre elas, a produção volta e é conferida.

| Bloco | Janela do script | Produção | Duração prevista | Conteúdo e critério de passagem |
| --- | --- | --- | --- | --- |
| 0. Preparação | — | no ar | 30 min | Retrato; `verificar_exclusividade` (`python -m scripts.exclusividade --modo inicio`, como na E0); `sha256sum -c` dos arquivos do 9B (evidências da P4); conferência da P4 aplicada (`revisao_do_modelo` comprovada) ou da decisão de aceitar a limitação; turno de teste com a produção no ar; aviso aos usuários e ao painel |
| **1. Ciclo A: recuperação pelo `finally`** (sempre o primeiro teste) | `ciclo_a`, `--duracao-min 20` (guarda aos 35 min) | desligada ~15 min | 25 min | R0, supervisão, R2 confirmado. B1 experimental (`pegasus-exp-vllm`) subindo até `/health`. Então o **SIGTERM** ao processo principal. O `finally` executa o R5 (com a ausência confirmada), o R6 (com a verificação), o R7 e o R8. **Passa se:** terminal `restaurada`, R7 `sucesso`, `supervisao_encerrada`, nenhuma `pegasus-exp-*` nem `pegasus-sup-*` carregada, retrato igual ao do bloco 0 (fora PIDs e horários), sem `ALERTA` |
| Intervalo | — | no ar | 10 min | Retrato; turno de teste; comparação com o bloco 0 |
| **2. Ciclo B: recuperação pela guarda** | `ciclo_b`, `--duracao-min 5` (guarda aos **20 min**) | desligada ~27 min | 32 min | R0, supervisão, R2, B1 subindo. Por volta dos 8 min, **SIGKILL** no processo principal: o `finally` não roda, e a B1 continua na GPU. A vigia segue a cada 30 s. A guarda dispara aos 20 min (registrar o atraso; tolerância de 2 s) e executa R5, R6, R7 e o seu R8, e registra o encerramento (`encerrada_por: guarda`). **Passa se:** os mesmos critérios do ciclo A, mais o disparo dentro da tolerância e a janela encerrada (a seguinte não fica bloqueada) |
| Intervalo | — | no ar | 10 min | idem |
| **3. Janela principal** | `principal`, `--duracao-min 170` (guarda aos 185 min) | desligada ~180 min | 180 min | **3a. Instrumentação (60 min):** API experimental (`pegasus-exp-api`, porta 8110, tablets `exp-*`, dublê de ferramentas) com a B1; conferência dos eventos da E2, §7.1, contra o protocolo. **3b. Cache (30 min):** marcadores de comprimento fixo da E2, §11, com a B1. **3c. F1 de B0 e B1 (60 min):** em cada uma, carga com a revisão fixa (`--revision b7b02b9b…` ou o caminho do snapshot), memória com o pico do Whisper (E2, §9.1), 21 pedidos (18 sem a AU8) e determinismo com 5 repetições a temperatura 0. Coletor da E1 o tempo todo. **3d. Encerramento (~15 min):** R5, R6, R7 e R8 pelo fluxo normal |
| 4. Restauração e acompanhamento | — | no ar | 30 min | Retrato final igual ao do bloco 0; turno de teste; `/status`; pedido do painel (pelo responsável dele); `journalctl` sem erros novos; hashes do R0 iguais; relatório preliminar |
| **Reserva de rollback** | — | — | **45 min** | só usada se algum R6 não restaurar (abaixo) |

**Totais:**
- produção desligada: cerca de 3 h 45 min (15 + 27 + 180 min);
- relógio, sem a reserva: cerca de 5 h 20 min; com a reserva, até cerca de 6 h 05 min;
- GPU: cerca de 3 h 40 min de uso experimental;
- esforço humano: cerca de 6 h de acompanhamento e 3 h de relatório.

**Tempo máximo de indisponibilidade: 4 h 30 min**, contados do primeiro R2 até a produção restaurada e com o R7 em `sucesso`, já contando a reserva de rollback. Se o relógio da janela principal mostrar que a restauração não terminaria dentro desse limite, os blocos 3c, 3b e 3a são cortados, nesta ordem, até caber. **A restauração tem prioridade sobre qualquer medição.**

## 5. Rollback

1. **Automático, em cada janela do script:** R5, depois R6 (só com LIVRE e com o R0 íntegro), depois R7, pelo `finally` ou pela guarda. A vigia desliga a produção se aparecer conflito depois da restauração.
2. **Se o R6 não restaurar** (`nao_restaurada`, `desligada_por_conflito` ou `desligamento_nao_confirmado`):
   - a produção fica desligada, com o alerta em `$EXP/ALERTA` e no journal;
   - o operador avisa o coordenador na hora;
   - com a causa entendida, e se a verificação der LIVRE, o coordenador manda `python -m scripts.janela restaurar --coordenador --janela <id>`;
   - não há nova tentativa automática.
3. **Se nem isso restaurar** dentro da reserva de 45 min:
   - o coordenador decide pelo `pegasus-ligar` manual, a ferramenta normal da produção. Ela não reproduz um R0 parcial, mas, nesta janela, o R0 tem as três unidades ativas;
   - antes do `pegasus-ligar`, a mesma `verificar_exclusividade`;
   - os arquivos da produção não mudam na janela (R1), então isso sobe a mesma configuração.
4. **A janela termina** depois de qualquer rollback que não seja o automático do fluxo normal: os blocos seguintes não rodam.

## 6. Critérios de interrupção imediata

Cada um destes leva ao R5 e ao R6, e a janela termina:

- verificação de exclusividade CONFLITO ou INCONCLUSIVO, antes ou durante (vigia a cada 30 s);
- qualquer sinal de atividade do SciTech Ear;
- falha do ciclo A ou do ciclo B pelos critérios de passagem;
- hash de algum arquivo do R0 alterado;
- R2, R5 ou R8 sem confirmação;
- disparo da guarda fora do ciclo B, ou fora da tolerância de 2 s no ciclo B;
- OOM que afete o Whisper experimental;
- comportamento inesperado do systemd, como um código ou estado não previsto na §4.3;
- tempo de indisponibilidade projetado acima de 4 h 30 min.

## 7. Registros e evidências

- **Por janela do script:**
  - `$EXP/execucoes/<id>/r0.json` e `relatorio_janela.json`;
  - o estado e o histórico;
  - o `ALERTA`, se houver;
  - o journal das unidades transitórias.
- **Por medição:**
  - o `run.json`, com o commit do branch, o modelo, a revisão e os hashes dos arquivos do snapshot (P4, `evidencias_ensaios/P4/`);
  - os resultados brutos e o coletor.
- **Retratos** antes, entre e depois.
- O relatório da janela, com o `SHA256SUMS`, vai ao auditor antes de qualquer janela seguinte.
