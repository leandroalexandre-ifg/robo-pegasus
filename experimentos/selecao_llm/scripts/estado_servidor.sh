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
systemctl --user list-units --all --no-legend --plain 'pegasus-exp-*' 'pegasus-sup-*'
echo "total: $(systemctl --user list-units --all --no-legend --plain 'pegasus-exp-*' 'pegasus-sup-*' | wc -l)"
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
echo "processos experimentais (ensaio_e2, pegasus-exp, pegasus-sup): $(ps -u "$(id -u)" -o args= | grep -cE '[s]cripts\.ensaio_e2|[p]egasus-(exp|sup)-')"
