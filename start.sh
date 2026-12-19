#!/usr/bin/env bash

PASTA_BOT="$(cd "$(dirname "$0")" && pwd)"
SESSAO="botki"

if ! tmux has-session -t "$SESSAO" 2>/dev/null; then
    echo "Iniciando o BotKi..."
    CMD="if [ -f venv/bin/activate ]; then source venv/bin/activate; fi; PYTHON_BIN=\$(command -v python3 || command -v python); if [ -z \"\$PYTHON_BIN\" ]; then echo 'Python nao encontrado no PATH.' >&2; exit 1; fi; exec \"\$PYTHON_BIN\" bot.py"
    tmux new-session -d -s "$SESSAO" -c "$PASTA_BOT" "$CMD"
    sleep 1
else
    echo "O BotKi ja estava rodando. Abrindo o console..."
fi

exec tmux attach -t "$SESSAO"
