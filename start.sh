#!/data/data/com.termux/files/usr/bin/bash

PASTA_BOT="$(cd "$(dirname "$0")" && pwd)"
SESSAO="botki"

if ! tmux has-session -t "$SESSAO" 2>/dev/null; then
    echo "Iniciando o BotKi..."
    tmux new-session -d -s "$SESSAO" -c "$PASTA_BOT" "source venv/bin/activate && python bot.py | tee -a bot.log"
else
    echo "O BotKi ja estava rodando. Abrindo o console..."
fi

# Entra direto no console do bot
exec tmux attach -t "$SESSAO"