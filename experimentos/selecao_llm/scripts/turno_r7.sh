#!/bin/bash
# Turno de teste do R7 (E2, §4.3) e da validação da P4: um turno de texto pela API da
# PRODUÇÃO (porta 8100), com o tablet "bateria" (registro marcado como teste).
#
# O cliente é o da produção, com o pegasus.env carregado só no ambiente deste processo
# (como no uso documentado do scripts.cliente_ws); nada é impresso dele. A fala é a
# sintética de $EXP/janela/falas/pergunta_r7.wav (gerar_falas.py, Piper na CPU).
#
# Uso (pela janela: --turno-de-teste <este arquivo>): turno_r7.sh [WAV] [SAIDA]
set -eu
EXP=${PEGASUS_EXP:-/data/projects/leandro/robo-pegasus-experimentos}
PRODUCAO=/data/projects/leandro/robo-pegasus
WAV=${1:-$EXP/janela/falas/pergunta_r7.wav}
SAIDA=${2:-$EXP/tmp/resposta_r7.wav}
unset PYTHONPATH
cd "$PRODUCAO/servidor"
set -a
. "$HOME/.config/robo-pegasus/pegasus.env"
set +a
unset PEGASUS_TOKEN
exec "$PRODUCAO/.venv/bin/python" -m scripts.cliente_ws "$WAV" -o "$SAIDA" \
    --url "ws://127.0.0.1:${PEGASUS_PORTA_API:-8100}/ws"
