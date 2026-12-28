# Análise de Incidente — Falha no Backup Automático (28/12/2026)

Este documento analisa a falha ocorrida no backup automático em produção no Termux em **28/12/2026 às 02:55**, cruzando os logs do `backup.log`, o `latest.log` do PaperMC, o código atual do **BotKi** (`servicos/sistema.py` e `servicos/backup_service.py`) e as alterações feitas nos atalhos `Bot`/`Pl`/`Mc` do `~/.bashrc` no dia **27/12/2026**. Ao final, apresenta a proposta de correção definitiva.

---

## 1. Evidências Analisadas

### 1.1. `backup.log` da falha (28/12/2026 — horário BRT)

```text
[28/12/2026 02:55:00] [INFO] Backup iniciado (origem: automatico, timeout: 60 min).
[28/12/2026 02:55:00] [INFO] Servidor estava ONLINE no inicio do backup.
[28/12/2026 02:55:00] [INFO] Iniciando contagem regressiva de 5 minutos no chat do servidor.
[28/12/2026 03:01:02] [ERRO] Nao foi possivel desligar o servidor com seguranca: O processo Java nao encerrou em 60s.
[28/12/2026 03:01:02] [ERRO] Backup finalizado com status FALHA em 6min 02s.
[28/12/2026 03:01:02] [INFO] Religando o servidor, pois ele estava online antes do backup...
[28/12/2026 03:01:02] [AVISO] O processo Java ainda esta ativo; nao e necessario iniciar o Minecraft.
```

Três fatos objetivos desse log:
1. **`processo_java_ativo()` retornou `True` durante todo o ciclo** (`02:55:00`, nas 30 checagens entre `03:00:00` e `03:01:02`, e novamente em `03:01:02`).
2. **Todos os `tmux send-keys -t minecraft` (7 avisos `say` + `stop`) retornaram sucesso (`rc=0`)** — provando que a sessão `tmux` `minecraft` existia.
3. **O `stop` não encerrou o processo Java em 60s**, mas posteriormente o administrador encontrou o Minecraft **parado**.

### 1.2. `latest.log` do PaperMC (backup de sucesso do dia 26/12/2026 — horário UTC)

```text
[05:55:00] [Server thread/INFO]: [Not Secure] [Server] [Aviso] O servidor vai fechar em 5 minutos para backup diario!
...
[06:00:00] [Server thread/INFO]: System chat: Stopping the server
[06:00:00] [Server thread/INFO]: Stopping server
[06:00:00] [Server thread/INFO]: [SkinsRestorer] Disabling SkinsRestorer v15.12.7
...
[06:00:01] [Server thread/INFO]: Saving worlds
...
[06:00:01] [Server thread/INFO]: Waiting for all RegionFile I/O tasks to complete...
[06:00:01] [Server thread/INFO]: All RegionFile I/O tasks to complete
[06:00:01] [Server thread/INFO]: [MoonriseCommon] Awaiting termination of worker pool for up to 60s...
[06:00:01] [Server thread/INFO]: [MoonriseCommon] Awaiting termination of I/O pool for up to 60s...
```

*(Observação: o log do PaperMC grava em UTC — `05:55` UTC = `02:55` BRT e `06:00` UTC = `03:00` BRT. Além disso, o servidor limpo tem apenas **2,67 GB**.)*

Esse trecho revela um detalhe decisivo: **o próprio PaperMC (`MoonriseCommon` e `ChunkHolderManager`) possui esperas internas de até 60 segundos para encerrar cada *pool* (`worker pool` e `I/O pool`) durante o `stop`**, mesmo depois de já ter salvo todos os mundos em ~1 segundo.

---

## 2. Causa Raiz Entendida

### Causa Principal — Timeout do BotKi (`60s`) empatado com os timeouts internos do PaperMC (`60s` cada) + bug de corrida no religamento

Como `TIMEOUT_PARAR_MC` no BotKi está fixado em **60 segundos**, basta **um** dos *pools* internos do PaperMC (`worker pool` ou `I/O pool`) ou algum plugin (`SkinsRestorer`, `packetevents`, etc.) segurar o encerramento até o limite interno de 60s do próprio PaperMC para o shutdown passar de 60s (ex.: **61–65s**):

1. Às `03:00:00` (`06:00:00` UTC), o BotKi envia `stop`.
2. O PaperMC desabilita plugins e salva os mundos em ~1s, mas fica aguardando o encerramento de um dos *pools* do `MoonriseCommon` por até 60s (chegando a ~`03:01:02+`).
3. Às `03:01:02` (60s exatos), `parar_minecraft()` perde a corrida por poucos segundos e aborta o backup com `O processo Java nao encerrou em 60s`.
4. **No mesmo segundo (`03:01:02`)**, `_religar_servidor()` executa `if await processo_java_ativo():` — como o processo Java ainda está nos instantes finais do shutdown, retorna `True` e o bot desiste de religar:
   > `O processo Java ainda esta ativo; nao e necessario iniciar o Minecraft.`
5. **Logo em seguida**, o PaperMC conclui o encerramento e fecha o processo Java de vez. Por isso, quando o administrador olhou o celular mais tarde, o servidor estava **parado**, dando a impressão de que nunca esteve ligado.

### Fatores Secundários / Proteções Preventivas (interação com `tmux` e atalhos `~/.bashrc`)

Embora o log do PaperMC aponte fortemente para o **timeout de 60s + corrida no religamento** como explicação direta do incidente, a análise do código também identificou fragilidades reais na interação entre o BotKi e os novos atalhos `mc`/`pl`/`Bot` do `~/.bashrc` que podem causar falhas idênticas no futuro:

1. **`pgrep -f r"java.*paper\.jar"` amplo demais:** pode gerar falso positivo com qualquer wrapper `bash -c` ou script contendo `java` e `paper.jar` na linha de comando, ou com processo Java órfão fora da sessão `tmux` `minecraft`.
2. **`tmux send-keys` sem validação de estado do pane:** se a sessão `minecraft` estiver com pane morto (`remain-on-exit` / `pane_dead=1`), presa em modo de rolagem (`copy-mode` / `pane_in_mode=1`, comum ao usar o atalho `mc` para dar `attach` no celular e rolar a tela) ou com texto parcial digitado no prompt, `tmux send-keys` retorna sucesso (`rc=0`), mas o `stop` nunca chega ao console do PaperMC.
3. **Falta de diagnóstico automático em caso de timeout:** hoje `parar_minecraft()` não registra as últimas linhas do console do Minecraft nem o estado do pane/PIDs quando o `stop` estoura o tempo.

---

## 3. Comandos Opcionais de Conferência no Termux (para confirmar o dia 28)

Caso queiram confirmar 100% no log do dia 28/12 (lembrando que o PaperMC loga em **UTC**):

```bash
# 1. Conferir o shutdown do dia 28 nos logs do PaperMC (02:55-03:02 BRT = 05:55-06:02 UTC)
zgrep -E "05:55|06:00|06:01|06:02|Stopping|Awaiting termination" ~/servidor/logs/2026-12-28-*.log.gz ~/servidor/logs/latest.log 2>/dev/null

# 2. Ver estado real das sessoes/panes do tmux
tmux list-panes -a -F "#{session_name}:#{window_index}.#{pane_index} cmd=#{pane_current_command} dead=#{pane_dead} mode=#{pane_in_mode}"

# 3. Ver exatamente o que o pgrep encontra
pgrep -af "java.*paper\.jar"
```

---

## 4. Proposta de Resolução Definitiva

### 4.1. Aumentar e tornar configurável o `TIMEOUT_PARAR_MC` (`config.py`)
- Subir o padrão de `60` para **`150` segundos** (com leitura opcional via `.env`, ex.: `TIMEOUT_PARAR_MC=150`), ficando acima dos dois limites internos de 60s do PaperMC (`worker pool` + `I/O pool`) com margem de folga.
- Como o loop de `parar_minecraft()` verifica a cada 2s e retorna imediatamente assim que o Java encerra, desligamentos normais continuam levando ~2–4s.

### 4.2. Corrigir a corrida no `_religar_servidor()` (`servicos/backup_service.py`)
- Em `_religar_servidor()`, se `processo_java_ativo()` ainda for `True` após uma falha no `stop`, checar também `servidor_pronto_para_entrar()`:
  - Se a **porta `25565` já fechou** (sinal claro de que o PaperMC está finalizando o shutdown), aguardar até mais 60s para o processo Java encerrar por completo e, assim que encerrar, **religar o servidor normalmente**.
  - Só pular o religamento se tanto o processo Java **quanto** a porta `25565` continuarem ativos (ou seja, o servidor realmente permaneceu rodando).
- Antes da contagem regressiva de 5 minutos, validar se a sessão `tmux` `minecraft` está viva (evitando aguardar 5 minutos enviando `say` para um console indisponível).

### 4.3. Endurecer detecção do Java e envio de comandos no `tmux` (`servicos/sistema.py`)
1. **Detecção precisa do Java:** trocar `pgrep -f r"java.*paper\.jar"` por checagem do binário real `java` (`pgrep -a -x java` + filtro por `paper.jar` em Python, ignorando zumbis `<defunct>`).
2. **Proteção no `enviar_comando_console()`:**
   - Validar `_sessao_tmux_viva(SESSAO_TMUX)` antes de enviar teclas (evita falso sucesso em pane morto por `remain-on-exit`).
   - Verificar `#{pane_in_mode}` e enviar `tmux send-keys -t minecraft -X cancel` automaticamente se a aba estiver em `copy-mode`.
3. **Limpeza de linha e diagnóstico no `parar_minecraft()`:**
   - Enviar `C-u` (`Ctrl+U`) antes de `stop` para limpar qualquer texto parcial no prompt.
   - Se o `Java` estiver rodando fora da sessão `tmux` `minecraft` (órfão), registrar `[ERRO]` explícito com os PIDs encontrados (em vez de mandar `stop` no escuro).
   - Em caso de timeout, logar as últimas 15 linhas do console do Minecraft (`ler_tela_minecraft(15)`) e o estado do pane/PIDs para diagnóstico imediato.

### 4.4. Boas práticas nos atalhos `~/.bashrc` do Termux
- Rodar `./start.sh` diretamente na sessão `tmux` `minecraft` (sem wrappers `bash -c "... java ... paper.jar ..."`).
- Garantir que `remain-on-exit` sempre volte para `off` e manter janela/pane únicos na sessão `minecraft`.

---

## 5. Resumo das Mudanças Propostas no Código

| Arquivo | Mudança Proposta |
| :--- | :--- |
| `config.py` | Aumentar `TIMEOUT_PARAR_MC` padrão para `150` (com leitura opcional do `.env`). |
| `servicos/backup_service.py` | Corrigir `_religar_servidor()` para aguardar o fim do shutdown quando a porta `25565` já fechou e então religar; validar sessão `tmux` viva antes da contagem regressiva. |
| `servicos/sistema.py` | Trocar `pgrep -f` por `pgrep -a -x java` + filtro `paper.jar`; validar `_sessao_tmux_viva` e cancelar `copy-mode` em `enviar_comando_console()`; enviar `C-u` antes de `stop` e logar console/PIDs em caso de timeout no `parar_minecraft()`. |

> Correções aplicadas em `config.py`, `servicos/sistema.py` e `servicos/backup_service.py`.
