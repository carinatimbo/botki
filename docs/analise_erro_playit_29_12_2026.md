# Análise de Incidente e Plano de Correções — Playit, `/iniciar`, `/parar` e Retenção do Backup (29/12/2026)

Este documento consolida o diagnóstico do problema de falso OFFLINE / fechamento imediato do **Playit** em produção no Termux (incluindo evidências coletadas diretamente no celular entre 25/12 e 29/12/2026) e reúne todas as correções e melhorias planejadas antes da implementação no código.

---

## 1. Evidências Coletadas em Produção (Termux)

### 1.1. `backup.log` de 29/12/2026
```text
[29/12/2026 02:55:00] [INFO] Backup iniciado (origem: automatico, timeout: 60 min).
[29/12/2026 02:55:00] [INFO] Servidor estava ONLINE no inicio do backup.
[29/12/2026 02:55:00] [INFO] Iniciando contagem regressiva de 5 minutos no chat do servidor.
[29/12/2026 03:00:02] [INFO] Servidor desligado com seguranca em ~2s.
[29/12/2026 03:02:50] [INFO] Compactacao concluida: 2639.8 MB em 2min 47s.
[29/12/2026 03:05:56] [INFO] Upload concluido em 3min 05s.
[29/12/2026 03:05:59] [INFO] Backup finalizado com status SUCESSO em 10min 59s.
[29/12/2026 03:05:59] [INFO] Religando o servidor, pois ele estava online antes do backup...
[29/12/2026 03:06:01] [AVISO] Nao foi possivel religar o Playit: A sessao do Playit fechou sozinha.
[29/12/2026 03:06:27] [INFO] Servidor religado e aceitando conexoes em ~26s.
----------------------------------------
STATUS=SUCESSO
RELIGAR_SERVIDOR=FALHA
```

### 1.2. Evidências adicionais do celular (`bot.log` e `/proc`)
- A correção da `1.4.1` para o `stop` do backup funcionou normalmente (`Servidor desligado com seguranca em ~2s`, backup de `2639.8 MB` enviado ao Drive).
- O erro `"A sessao tmux do Playit encerrou logo apos iniciar."` / `"A sessao do Playit fechou sozinha."` **já ocorria desde 25/12** (antes da `1.4.1`):
  - `25/12 03:06:20` e `26/12 03:06:34` (pós-backup)
  - `27/12 11:30`, `12:08`, `14:37` (`/iniciar`)
  - `29/12 03:05:59` (pós-backup) e `06:31`, `06:34`, `07:04`, `08:02` (`/iniciar`)
- Na coleta de `29/12 ~08:18`, havia **processos órfãos vivos desde `27/12 ~18:20`** sem nenhuma sessão `playit` no `tmux`:
  - `PID 4000` (`PPID` = servidor `tmux`): `proot ... env HOME=/root /usr/local/bin/playit`
  - `PID 4006` (`PPID 4000`): `comm='/usr/local/bin/'` | `cmdline='/usr/local/bin/playit'`
- **Detalhe importante do kernel Linux/Android:** `/proc/<pid>/comm` trunca o nome em **15 caracteres** (`"/usr/local/bin/"`), fazendo checagens por `pgrep -x playit` ou apenas por `comm` falharem quando o binário roda via caminho absoluto no `proot`.

*(Nota sobre revisão extra do relatório do Termux: as linhas `Comando /backup solicitado por .ibuul` sem `[BACKUP]` depois no `bot.log` **não são bug** — `/backup` é apenas comando de consulta ao último `backup.log`.)*

---

## 2. Comparação `1.4.0` vs `1.4.1` (`git diff 1.4.0..1.4.1`)

A única mudança que tocava o fluxo do Playit entre `1.4.0` e `1.4.1` foi a refatoração de `_sessao_tmux_viva()` para `_listar_panes_tmux()` em `servicos/sistema.py` (trocando `tmux has-session` + `list-panes -F "#{pane_dead}"` por uma única chamada `list-panes` com separador `\t` e validação estrita `len(partes) != 4`).

As evidências do celular confirmaram que **não foi a `1.4.1` que introduziu o bug** (ele já ocorria desde 25/12), mas manteremos o reforço defensivo de `_listar_panes_tmux()` + `has-session` como proteção adicional.

---

## 3. Causas Raiz Confirmadas (Efeito Dominó)

1. **Falso negativo em `_SINAIS_ERRO_PLAYIT` / `_tem_erro_config_playit()` (`servicos/sistema.py`):**
   - `"failed to"` genérico e `"claim"` solto (ignorando só `claim_instructions`) disparam falso negativo em túneis saudáveis do Playit v1.2+/v2.1+ — especialmente com logs normais de IPv6 (`failed to send initial ping`, `failed to ping tunnel server`) ou tentativas de conexão enquanto o Minecraft está desligado durante o backup (`failed to connect`).
2. **`tmux kill-session -t playit` direto deixando `proot` + `playit` órfãos:**
   - Ao receber falso `False` de `playit_ativo()`, `iniciar_playit()` executa `tmux kill-session -t playit` direto (o mesmo ocorre em erro de config e em timeout).
   - No `proot-distro` do Termux, isso mata a aba do `tmux`, mas pode deixar os processos `proot` + `playit` vivos em segundo plano.
   - Nas tentativas seguintes de subir o Playit, o novo processo conflita com o órfão e fecha em 1–2s (`A sessao do Playit fechou sozinha.`), enquanto o órfão continua rodando fora do `tmux` (por isso o servidor continua acessível ou o processo aparece vivo no celular, mas o bot acusa Playit OFF).
3. **Ausência de `remain-on-exit on` na inicialização do Playit:**
   - Quando o Playit fecha em 1–2s na partida, o `tmux` destrói o pane antes de o bot conseguir ler a tela — deixando o `bot.log` sem o erro real.
4. **Bloqueio desnecessário no `/iniciar`:**
   - Em `comandos/servidor.py`, se `iniciar_playit()` falhar, `/iniciar` aborta imediatamente sem tentar iniciar o PaperMC.

---

## 4. Plano de Correções e Melhorias Propostas

### 4.1. Refinar sinais de erro do Playit (`servicos/sistema.py`)
- Em `_SINAIS_ERRO_PLAYIT`:
  - Remover `"failed to"` genérico.
  - Substituir `"claim"` solto por padrões específicos de agente não reivindicado (`"claim your agent"`, `"playit.gg/claim"`).
  - Manter erros fatais reais: `"playitd error:"`, `"command not found"`, `"shutdown complete"`, `"secret key invalid"`.
- Aplicar os mesmos padrões específicos em `_tem_erro_config_playit()` (`"command not found"`, `"claim your agent"`, `"playit.gg/claim"`, `"secret key invalid"`).

### 4.2. Tornar `_listar_panes_tmux()` e `_sessao_tmux_viva()` resilientes (`servicos/sistema.py`)
- Trocar o separador `\t` por `|` em `_listar_panes_tmux()` (`"#{window_index}.#{pane_index}|#{pane_current_command}|#{pane_dead}|#{pane_in_mode}"`) com parse defensivo (`split("|", 1)` + `rsplit("|", 2)` para não quebrar mesmo se `pane_current_command` contiver `|`).
- Restaurar `tmux has-session -t <sessao>` em `_sessao_tmux_viva()`: se a sessão existe mas `_listar_panes_tmux()` retornar vazio por qualquer motivo, não gerar falso negativo (só retornar `False` se todos os panes retornados estiverem com `dead == True`).

### 4.3. Encerramento limpo (`parar_playit()`) e partida diagnóstica em `iniciar_playit()` (`servicos/sistema.py`)
- **Detecção de processos `playit`/`playitd` e `proot` via `/proc` (compatível com Termux e Docker):**
  - Ler `/proc/<pid>/stat` (para obter `state` e `ppid`), `/proc/<pid>/comm` e `/proc/<pid>/cmdline`.
  - **Ignorar processos zumbis (`state == "Z"` / `<defunct>`)** para evitar falso positivo em containers Docker onde PID 1 (`tail -f /dev/null`) não recolhe zumbis.
  - Reconhecer tanto **`playit`** (Termux) quanto **`playitd`** (Docker v2.1.0), validando `comm` e `args[0]` (`playit`, `playitd`, `.../playit`, `.../playitd`) para contornar o truncamento de 15 caracteres do `comm` no `proot`.
  - Identificar o processo `proot` pai via `PPID` quando `proot` estiver no `comm` e `playit` na linha de comando.
- **Nova função pública `parar_playit(timeout: float = 8.0) -> bool`:**
  1. Se a sessão `tmux` `playit` estiver viva, envia `C-c` (`tmux send-keys -t playit C-c`) e aguarda encerramento limpo até `timeout`.
  2. Se restarem processos `playit`/`playitd` órfãos (e seus `proot` pais), envia `SIGTERM`, aguarda até 3s, e aplica `SIGKILL` em qualquer PID sobrevivente do conjunto de alvos (incluindo o `proot` pai se sobreviver ao filho).
  3. Por fim, se a sessão `tmux` `playit` ainda existir, executa `tmux kill-session -t playit`.
  - Substituir os 3 `tmux kill-session -t playit` diretos em `iniciar_playit()` por `await parar_playit()`.
- **`remain-on-exit on` temporário em `iniciar_playit()`:**
  - Abrir a sessão com `tmux new-session -d -s playit "sleep 30"`, aplicar `tmux set-window-option -t playit remain-on-exit on` e iniciar o comando real com `tmux respawn-pane -k -t playit <COMANDO_PLAYIT>`.
  - Se o pane morrer nos primeiros segundos, capturar `ler_tela_playit(80)` e gravar a tela real no `bot.log` antes de chamar `parar_playit()`.
  - Assim que `_tela_playit_conectada()` confirmar conexão, voltar `remain-on-exit` para `off`.

### 4.4. Melhoria no `/iniciar` — subir o PaperMC mesmo se o Playit falhar (`comandos/servidor.py`)
- Se `iniciar_playit()` retornar `False`, registrar aviso no log e **continuar normalmente** executando `iniciar_sessao_minecraft()` e `aguardar_minecraft_pronto()` (igual ao comportamento do `_religar_servidor()` no backup).
- No resultado final enviado ao Discord:
  - Se o Minecraft ficou `pronto` mas o Playit falhou: avisar que o servidor está **ONLINE**, porém o **Playit falhou** (orientando tentar `/iniciar` novamente para religar o túnel ou acionar `NOME_ADMIN`).
  - Se o Minecraft caiu ou deu timeout: informar junto que o Playit também falhou.

### 4.5. Melhoria no `/parar` — encerrar o Playit junto com o Minecraft (sem afetar o backup) (`comandos/servidor.py`)
- O comando `/parar` passa a encerrar **tanto o Minecraft quanto o Playit** (chamando `parar_playit()` após `parar_minecraft()`), permitindo usar `/parar` + `/iniciar` como restart completo de tudo.
- Se o Minecraft já estiver offline mas o Playit ainda estiver rodando (sessão `tmux` ou processo órfão), `/parar` encerra o Playit e confirma no Discord.
- Se ambos já estiverem desligados, avisa que servidor e Playit já estão offline.
- **O backup (`servicos/backup_service.py`) NÃO chama `parar_playit()`:** durante o backup, apenas o PaperMC é desligado; o Playit permanece rodando intacto.

### 4.6. Retenção do backup por quantidade de arquivos (`config.py` e `servicos/backup_service.py`)
- Substituir a retenção por idade (`rclone delete --min-age <N>d`) por **retenção por quantidade de arquivos**, garantindo que **sempre fiquem os últimos `N` backups mais novos na nuvem**, mesmo se algum dia falhar ou o servidor ficar parado.
- Nova variável `BACKUP_RETENCAO_QUANTIDADE` em `config.py` (padrão `7`), com **fallback automático** para `BACKUP_RETENCAO_DIAS` caso o `.env` em produção ainda utilize o nome antigo.
- Em `_aplicar_retencao()` (`servicos/backup_service.py`):
  1. Listar backups com `rclone lsf --files-only --include "backup-tribu-ki-*.tar.gz" <destino>`.
  2. Ordenar os nomes (o padrão `backup-tribu-ki-YYYY-MM-DD_HH-MM.tar.gz` garante ordem cronológica exata).
  3. Se `len(arquivos) > BACKUP_RETENCAO_QUANTIDADE`, apagar apenas os excedentes mais antigos (`arquivos[:-BACKUP_RETENCAO_QUANTIDADE]`) via `rclone deletefile <destino>/<arquivo>`.

### 4.7. Ajuste menor no comando de atualização do `README.md`
- Na instrução de atualização do Termux (`README.md:174`), proteger `tmux kill-session -t botki` com `(tmux kill-session -t botki 2>/dev/null || true)` para que o `git pull && bash ./start.sh` rode normalmente mesmo se a sessão `botki` já estiver fechada.

---

## 5. Resumo das Alterações Planejadas

| Arquivo | Função / Trecho | Mudança Planejada |
| :--- | :--- | :--- |
| `servicos/sistema.py` | `_SINAIS_ERRO_PLAYIT` e `_tem_erro_config_playit()` | Remover `"failed to"` genérico e trocar `"claim"` solto por `"claim your agent"` / `"playit.gg/claim"`. |
| `servicos/sistema.py` | `_listar_panes_tmux()` e `_sessao_tmux_viva()` | Separador `|` defensivo e confirmação via `tmux has-session`. |
| `servicos/sistema.py` | `parar_playit()` e `iniciar_playit()` | Encerramento limpo com `C-c` + limpeza de órfãos `playit`/`playitd`/`proot` via `/proc` (ignorando zumbis `Z`) + `remain-on-exit on` temporário na partida para logar erro real. |
| `comandos/servidor.py` | `/iniciar` | Continuar iniciando o PaperMC mesmo se o Playit falhar, avisando a falha do Playit na resposta final. |
| `comandos/servidor.py` | `/parar` | Encerrar o Playit junto com o Minecraft via `parar_playit()` (sem alterar o backup, que continua sem parar o Playit). |
| `config.py` e `servicos/backup_service.py` | `BACKUP_RETENCAO_QUANTIDADE` e `_aplicar_retencao()` | Trocar retenção por dias para retenção dos últimos `N` arquivos (`rclone lsf` + `rclone deletefile`), com fallback para `BACKUP_RETENCAO_DIAS`. |
| `README.md` | Comando de atualização no Termux | Proteger `tmux kill-session -t botki` com `|| true` e atualizar referência da retenção por quantidade. |

> Correções e melhorias aplicadas em `servicos/sistema.py`, `comandos/servidor.py`, `config.py`, `servicos/backup_service.py`, `.env.example`, `README.md` e `docs/contexto_do_projeto_botki.md`.
