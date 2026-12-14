#!/usr/bin/env bash

PASTA_BOT="$(cd "$(dirname "$0")" && pwd)"
SESSAO="botki"

if ! tmux has-session -t "$SESSAO" 2>/dev/null; then
    echo "Iniciando o BotKi..."
    CMD="if [ -f venv/bin/activate ]; then source venv/bin/activate; fi && python bot.py"
    tmux new-session -d -s "$SESSAO" -c "$PASTA_BOT" "$CMD"
    sleep 1
else
    echo "O BotKi ja estava rodando. Abrindo o console..."
fi

exec tmux attach -t "$SESSAO"