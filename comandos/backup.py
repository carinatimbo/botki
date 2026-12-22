import discord
from discord import app_commands
from config import ARQUIVO_LOG_BACKUP, BACKUP_ATIVO, BACKUP_HORARIO_TEXTO, log
from comandos.comum import comando_adm, ler_ultimas_linhas, montar_mensagem_com_bloco
from servicos.backup_service import backup_em_andamento, ler_resumo_ultimo_backup


def _descrever_status(resumo: dict[str, str]) -> str:
    status = resumo.get("STATUS", "DESCONHECIDO")

    if status == "SUCESSO":
        return "**SUCESSO** =D"
    if status == "FALHA":
        motivo = resumo.get("MOTIVO", "motivo não registrado")
        return f"**FALHA** =( — *{motivo}*"
    if status == "EM_ANDAMENTO":
        if backup_em_andamento():
            return "**EM ANDAMENTO** — tô fazendo o backup agora mesmo!"
        return "**INTERROMPIDO** — o backup não terminou (o bot pode ter sido reiniciado no meio)"
    return f"**{status}**"


def registrar_comandos_backup(tree: app_commands.CommandTree):
    @tree.command(name="backup", description="Mostra o resultado e o log do último backup do servidor")
    @comando_adm
    async def backup(interaction: discord.Interaction):
        log(f"Comando /backup solicitado por {interaction.user}")

        resumo = ler_resumo_ultimo_backup()
        if resumo is None:
            agendamento = (
                f"O automático tá agendado pra rodar todo dia às `{BACKUP_HORARIO_TEXTO}`."
                if BACKUP_ATIVO
                else "O backup automático tá desligado (`BACKUP_ATIVO=false`)."
            )
            await interaction.response.send_message(
                f"Ainda não rolou nenhum backup por aqui, então o `backup.log` nem existe! {agendamento}",
                ephemeral=True,
            )
            return

        linhas_resumo = [
            "**Último backup do servidor**",
            f"• Status: {_descrever_status(resumo)}",
            f"• Início: `{resumo.get('INICIO', '-')}`",
            f"• Término: `{resumo.get('TERMINO', '-')}`",
        ]
        if resumo.get("DURACAO"):
            linhas_resumo.append(f"• Duração: `{resumo['DURACAO']}`")
        if resumo.get("TAMANHO_MB") and resumo["TAMANHO_MB"] != "-":
            linhas_resumo.append(f"• Tamanho: `{resumo['TAMANHO_MB']} MB`")
        if resumo.get("ORIGEM"):
            linhas_resumo.append(f"• Origem: `{resumo['ORIGEM']}`")

        cabecalho = "\n".join(linhas_resumo) + "\n\n**backup.log:**\n"
        texto_log = "\n".join(ler_ultimas_linhas(ARQUIVO_LOG_BACKUP)) or "(log vazio)"

        mensagem = montar_mensagem_com_bloco(cabecalho=cabecalho, texto=texto_log)
        await interaction.response.send_message(mensagem, ephemeral=True)
