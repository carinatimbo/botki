# Plano de Implementação — Backup Automático para o Google Drive (BotKi)

Este documento descreve a arquitetura, o fluxo de segurança e os requisitos técnicos para implementar o sistema de **backup automático** do servidor de Minecraft (**Tribu Ki**) para o **Google Drive** dentro do projeto **BotKi**, mantendo total estabilidade no ambiente de produção (**Android/Termux**).

---

## 1. Objetivo e Princípio de Segurança

Realizar backups completos da pasta do servidor de Minecraft (`PASTA_SERVIDOR`) compactando os arquivos em `.tar.gz` e enviando-os para o Google Drive via **`rclone`**.

### Regra de Ouro (Ambiente Android/Termux)

**O servidor Minecraft deve permanecer completamente desligado durante toda a compactação e o upload.**

* **Motivo 1 (Integridade):** Evita corrupção de chunks e travamento de arquivos como `session.lock` enquanto o PaperMC escreve no disco.
* **Motivo 2 (Memória RAM e I/O):** No celular, o *startup* do Java (PaperMC) gera pico de consumo de RAM e CPU. Manter o servidor desligado até o `rclone` concluir o upload evita que o **OOM Killer** do Android mate o processo de backup ou o servidor, além de reduzir aquecimento e gargalo de I/O.

---

## 2. Tecnologia Escolhida: `rclone` via Subprocesso Assíncrono

Em vez de usar a API direta do Google Drive (`google-api-python-client`), utilizar o **`rclone`** chamado via `asyncio.create_subprocess_exec` (**reaproveitando o helper `_executar_comando` de `servicos/sistema.py`**).

**Vantagens para o BotKi:**
* Autenticação configurada uma única vez (`rclone config`) com renovação automática de token.
* Baixíssimo consumo de RAM (~15–30 MB).
* Retomada automática em oscilações de Wi-Fi.
* Nenhuma nova dependência pesada no `requirements.txt`.

---

## 3. Fluxo Completo de Execução

Todo o ciclo de backup (compactação, upload e retenção) deve ser protegido por um **tempo limite global configurável** (`BACKUP_TIMEOUT_MINUTOS`, padrão `60` = 1 hora) usando `asyncio.wait_for`.

1. **Verificação de Concorrência (Lock):**
   * Adquirir o `_lock_ciclo_vida` (compartilhado com `comandos/servidor.py`) para impedir que `/iniciar`, `/parar` ou outro backup rodem simultaneamente.

2. **Reinício do `backup.log` e Registro Inicial:**
   * **Apagar e recriar** o arquivo `backup.log` (na raiz do projeto, ex.: `ARQUIVO_LOG_BACKUP`) **sempre no início de uma nova execução**, garantindo que ele contenha exclusivamente os dados do **último backup realizado**.
   * Registrar no `backup.log`:
     * Data/hora de início.
     * Status inicial (`EM_ANDAMENTO`).
     * Origem do disparo (automático/agendado ou manual).

3. **Detecção de Estado Inicial:**
   * Verificar se o servidor está online (`estava_online = await processo_java_ativo()`).
   * *Regra:* O servidor **só será religado automaticamente ao final** se `estava_online` for `True`. Se já estava offline na hora do backup, ele permanece offline ao terminar (poupando bateria/RAM de madrugada).

4. **Avisos Globais e Parada Limpa (apenas se `estava_online == True`):**
   * Enviar contagem regressiva no chat do Minecraft **reutilizando `enviar_comando_console("say ...")`**:
     * `T - 5 min`: `[Aviso] O servidor vai fechar em 5 minutos para backup diario!`
     * `T - 1 min`: `[Aviso] Backup em 1 minuto! Salvem suas coisas e fiquem em um lugar seguro.`
     * `T - 10 seg`: Contagem final rápida (`10`, `5`, `3`, `2`, `1`).
   * **Reutilizar a lógica de parada segura** (`stop` + aguardar encerramento de `processo_java_ativo()` dentro de `TIMEOUT_PARAR_MC`). Se não encerrar a tempo, abortar o backup, registrar falha no `backup.log`.

5. **Compactação Seletiva (`.tar.gz` temporário):**
   * Gerar o arquivo em pasta temporária (ex.: `tempfile.gettempdir()` ou `/tmp`), nomeado como `backup-tribu-ki-YYYY-MM-DD_HH-MM.tar.gz`.
   * Executar via `tar -czf` com subprocesso assíncrono (para poder encerrar o processo imediatamente em caso de timeout) e **exclusões obrigatórias**:
     * `cache/`
     * `libraries/`
     * `versions/`
     * `logs/*.gz`
     * `*.tmp` / `session.lock`

6. **Upload para o Google Drive (`rclone copy`):**
   * Executar:
     ```bash
     rclone copy <caminho_tar_gz> <RCLONE_REMOTE>:<BACKUP_DESTINO_DRIVE>
     ```
   * Registrar no `backup.log` (e no `bot.log`) o tamanho final do arquivo (em MB) e o tempo gasto no upload.

7. **Limpeza Local e Política de Retenção no Drive:**
   * **Bloco `finally` obrigatório:** Sempre remover o `.tar.gz` temporário do celular após o término (seja sucesso, erro ou timeout) para não lotar o armazenamento interno.
   * Se o upload obteve sucesso, aplicar retenção no Drive:
     ```bash
     rclone delete --min-age <BACKUP_RETENCAO_DIAS>d <RCLONE_REMOTE>:<BACKUP_DESTINO_DRIVE>
     ```

8. **Tratamento de Timeout (`BACKUP_TIMEOUT_MINUTOS`, padrão `60` min):**
   * Se a execução ultrapassar o tempo limite configurado:
     * **Encerrar imediatamente** todos os subprocessos ativos do backup (`tar` / `rclone` via `proc.kill()` + `await proc.wait()`).
     * Registrar no `backup.log` e no `bot.log` o horário do cancelamento, o motivo (`TIMEOUT`) e o tempo decorrido.
     * Marcar o status do último backup como **FALHA (Tempo limite excedido)**.
     * Apagar o `.tar.gz` temporário.
     * **Religar o servidor** se `estava_online` era `True`.

9. **Finalização e Reabertura Segura:**
   * Registrar no `backup.log` o **status final** (`SUCESSO` ou `FALHA`), horário de término, duração total e tamanho (se gerado).
   * Persistir/manter os metadados de resumo do último backup (ex.: cabeçalho estruturado no próprio `backup.log` ou lido dele) para consulta rápida no comando `/backup`.
   * Se `estava_online == True`: **reutilizar as funções existentes** (`iniciar_playit()`, `iniciar_sessao_minecraft()`, `servidor_pronto_para_entrar()`) para subir o servidor novamente e notificar no Discord.

---

## 4. Comando `/backup` (ADM)

Criar o comando slash `/backup` protegido pelo decorador `@comando_adm` (`comandos/comum.py`) com o seguinte comportamento:

* **Função principal:** Consultar o resultado do **último backup** realizado.
* **O que deve exibir:**
  * Se o último backup foi feito com **SUCESSO** ou **FALHA** (incluindo motivo/timeout, se falhou).
  * O **horário** do último backup (início e/ou término).
  * O conteúdo do **`backup.log`** (em bloco ````text`), respeitando dinamicamente o limite de **2000 caracteres** do Discord (**reutilizar** a lógica de leitura/truncamento seguro já usada no `/log` em `comandos/geral.py`).
* **Caso nunca tenha rodado um backup:** Responder de forma amigável que o `backup.log` ainda não existe.
* **Resposta:** Efêmera (`ephemeral=True`), seguindo o padrão do `/log`.

---

## 5. Configuração no `config.py` e `.env.example`

Novas variáveis de ambiente opcionais:

* `BACKUP_ATIVO=false` — Liga/desliga o agendamento automático sem quebrar instalações sem `rclone`.
* `BACKUP_HORARIO=04:00` — Horário diário de execução. **Deve aceitar múltiplos formatos** via helper de parse no `config.py`:
  * Formato 24h: `03:00`, `04:00`, `23:30`, `3:00`.
  * Formato 12h com AM/PM: `03:00AM`, `04:00AM`, `03:00 AM`, `11:30PM`, `4am`.
* `BACKUP_TIMEOUT_MINUTOS=60` — Tempo limite máximo do processo de backup em minutos (padrão `60` = 1 hora).
* `BACKUP_RETENCAO_DIAS=7` — Quantidade de dias para manter backups no Google Drive.
* `RCLONE_REMOTE=gdrive` — Nome do remote configurado no `rclone`.
* `BACKUP_DESTINO_DRIVE=Backups-Minecraft` — Pasta de destino no Google Drive.

---

## 6. Integração com a Arquitetura do BotKi

* **`config.py`:**
  * Adicionar constante `ARQUIVO_LOG_BACKUP = BASE_DIR / "backup.log"` e parser flexível de `BACKUP_HORARIO`.
  * Reaproveitar `_ler_int_env()` para ler `BACKUP_TIMEOUT_MINUTOS`, `BACKUP_RETENCAO_DIAS` e `CANAL_AVISOS_ID`.
* **`servicos/backup_service.py` (novo módulo):**
  * Concentra compactação, upload via `rclone`, retenção no Drive, gerenciamento do `backup.log` (apagar/recriar/ler), controle de timeout global e verificação `shutil.which("rclone")`.
* **`comandos/servidor.py` (ou `comandos/backup.py`):**
  * Adicionar o comando `@comando_adm` `/backup` para exibir status, horário e log do último backup.
  * Configurar o agendador com `discord.ext.tasks.loop(time=...)` no `bot.py` apenas quando `BACKUP_ATIVO=true`.

---

## 7. Diretrizes Obrigatórias para o Agente de IA

1. **Reutilização Máxima de Código (DRY):** Não duplicar código existente no projeto.
   * **Obrigatório reaproveitar** funções de `servicos/sistema.py` (`_executar_comando`, `processo_java_ativo`, `enviar_comando_console`, `iniciar_playit`, `iniciar_sessao_minecraft`, `servidor_pronto_para_entrar`).
   * **Obrigatório reaproveitar** o `_lock_ciclo_vida` (extraindo para módulo compartilhado ou importando de forma limpa), o decorador `@comando_adm` e os helpers de `comandos/comum.py` e `config.py`.
   * **Obrigatório reaproveitar** a lógica de truncamento seguro de 2000 caracteres do `/log` (`comandos/geral.py`) ao exibir o `backup.log` no `/backup`.
   * Se alguma função auxiliar existente precisar de um pequeno ajuste para servir tanto ao fluxo normal quanto ao backup (ex.: retornar referência do subprocesso para permitir `kill()` em timeout), **refatore a função existente** em vez de copiar e colar uma nova versão.
2. **Assincronismo Estrito:** Nunca usar `time.sleep()` ou `subprocess.run()`. Usar `asyncio.sleep()`, `asyncio.create_subprocess_exec()` e `asyncio.wait_for()`.
3. **Resiliência Total:** Em caso de falha no `rclone`, erro de compactação ou timeout de 1 hora, sempre: registrar no `backup.log` e `bot.log`, encerrar subprocessos pendentes, remover o `.tar.gz` temporário e **religar o servidor se `estava_online` era `True`**.
4. **Tom e Logs:** Mensagens no Discord em Português (PT-BR), amigáveis e descontraídas. Logs de terminal/arquivo sem acentuação para compatibilidade com diferentes shells.