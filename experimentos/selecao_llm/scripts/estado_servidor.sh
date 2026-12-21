#!/usr/bin/env bash
# Retrato do estado do servidor antes e depois de cada ensaio (E0, E1, E2).
# Só leitura. Do SciTech Ear, só aparece o que o nvidia-smi lista; nenhuma unidade
# dele é consultada aqui. Do pegasus.env, só o hash.
set -u
PROD=/data/projects/leandro/robo-pegasus
EXP=/data/projects/leandro/robo-pegasus-experimentos
UV=~/.local/bin/uv

echo "data: $(date -Is)"
echo "## unidades do Pegasus"
for u in pegasus-llm pegasus-api pegasus-busca; do
  printf '%s ' "$u"
  systemctl --user show "$u" -p ActiveState -p SubState -p MainPID -p NRestarts \
    -p ActiveEnterTimestampMonotonic | tr '\n' ' '
  echo
done
echo "## unidades experimentais e de supervisão (pegasus-exp-*, pegasus-sup-*)"
# P3: processos pelos cgroups das unidades; falha de consulta é ERRO, nunca 0.
if unidades=$(systemctl --user list-units --all --no-legend --plain 'pegasus-exp-*' 'pegasus-sup-*'); then
  printf '%s\n' "$unidades" | grep . || true
  echo "total: $(printf '%s' "$unidades" | grep -c .)"
  n=0; erro=0
  for u in $(printf '%s\n' "$unidades" | awk 'NF {print $1}'); do
    if ! cg=$(systemctl --user show "$u" -p ControlGroup --value); then erro=1; continue; fi
    [ -n "$cg" ] || continue
    if ! pids=$(find "/sys/fs/cgroup$cg" -name cgroup.procs -exec cat {} +); then erro=1; continue; fi
    echo "  $u: $(echo $pids)"
    n=$((n + $(printf '%s' "$pids" | grep -c .)))
  done
  if [ "$erro" = 0 ]; then echo "processos nos cgroups das transitórias: $n"
  else echo "processos nos cgroups das transitórias: ERRO na consulta"; fi
else
  echo "total: ERRO na consulta (systemctl list-units)"
fi
echo "## GPU (listagem completa; a GPU0 tem defeito)"
nvidia-smi --query-gpu=uuid,memory.used,memory.total,utilization.gpu --format=csv,noheader 2>&1
echo "## processos de computação"
nvidia-smi --query-compute-apps=gpu_uuid,pid,used_memory --format=csv,noheader 2>&1 | sort
echo "## produção"
echo "HEAD: $(git -C "$PROD" rev-parse --short HEAD)"
echo "alterações (porcelain): $(git -C "$PROD" status --porcelain | wc -l)"
echo "freeze .venv: $("$UV" pip freeze --python "$PROD/.venv" 2>/dev/null | sha256sum | cut -c1-16)"
echo "pegasus.env (sha256): $(sha256sum ~/.config/robo-pegasus/pegasus.env | cut -c1-16)"
echo "llm.env -> $(readlink ~/.config/robo-pegasus/llm.env)"
echo "llm.env (sha256): $(sha256sum "$(readlink -f ~/.config/robo-pegasus/llm.env)" | cut -c1-16)"
echo "searxng.env (sha256): $(sha256sum ~/.config/robo-pegasus/searxng.env | cut -c1-16)"
echo "unidades do Pegasus (sha256):"
for f in ~/.config/systemd/user/pegasus-*; do
  echo "  $(basename "$f") $(sha256sum "$f" | cut -c1-16)"
done
echo "API /status: HTTP $(curl -s -o /dev/null -m 5 -w '%{http_code}' http://127.0.0.1:8100/status)"
echo "## experimento"
echo "repo: $(git -C "$EXP/repo" rev-parse --short HEAD)"
# P3: processos do venv experimental fora das unidades transitórias (ensaios lançados
# à mão, por exemplo). A cadeia de processos deste retrato (o próprio comando de
# inspeção e a sessão que o chamou) fica de fora, para não se contar a si mesma.
ancestrais=" "; p=$$
while [ -n "$p" ] && [ "$p" -gt 1 ]; do ancestrais="$ancestrais$p "; p=$(ps -o ppid= -p "$p" | tr -d ' '); done
pids=$(pgrep -u "$(id -u)" -f -- "$EXP/venvs/"); codigo=$?
if [ "$codigo" -gt 1 ]; then
  echo "processos do venv experimental fora das transitórias: ERRO na consulta (pgrep $codigo)"
else
  fora=""
  for pid in $pids; do
    case "$ancestrais" in *" $pid "*) continue ;; esac
    grep -qE 'pegasus-(exp|sup)-' "/proc/$pid/cgroup" 2>/dev/null && continue
    [ -d "/proc/$pid" ] || continue
    fora="$fora $pid"
    echo "  $pid $(ps -o args= -p "$pid" | cut -c1-150)"
  done
  echo "processos do venv experimental fora das transitórias: $(echo $fora | wc -w)"
fi
