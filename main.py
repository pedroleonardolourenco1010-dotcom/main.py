import discord
from discord.ext import commands
from discord import app_commands
from discord.ui import View, Button
import json
import os
from datetime import datetime

# ---------- CONFIG ----------
INTENTS = discord.Intents.all()
bot = commands.Bot(command_prefix="!", intents=INTENTS)

CONFIG_FILE = "farm_config.json"
SUBMISSIONS_FILE = "farm_submissions.json"
ACTIVE_FARMS = {}  # user_id -> channel_id

DEFAULT_CFG = {
    "approver_role_id": None,
    "meta": {
        "tipo": "Diária",
        "descricao": "Nenhuma meta configurada.",
        "quantidade": 0,
        "tipos": "Nenhum"
    },
    "logs_channel_id": None,
    "panel_style": "faixada"
}

# ---------- persistence ----------
def load_config():
    if os.path.exists(CONFIG_FILE):
        with open(CONFIG_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    else:
        save_config(DEFAULT_CFG)
        return DEFAULT_CFG.copy()

def save_config(cfg):
    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)

def load_submissions():
    if os.path.exists(SUBMISSIONS_FILE):
        with open(SUBMISSIONS_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    else:
        save_submissions({})
        return {}

def save_submissions(data):
    with open(SUBMISSIONS_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

cfg = load_config()
submissions = load_submissions()

# ---------- Views ----------
class AbrirFarmButton(View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="🌾 Abrir Pasta de Farm", style=discord.ButtonStyle.primary)
    async def abrir_pasta(self, interaction: discord.Interaction, button: Button):
        user = interaction.user
        if user.id in ACTIVE_FARMS:
            ch = interaction.guild.get_channel(ACTIVE_FARMS[user.id])
            if ch:
                return await interaction.response.send_message(
                    f"⚠️ Você já tem uma pasta aberta: {ch.mention}", ephemeral=True
                )
            else:
                ACTIVE_FARMS.pop(user.id, None)

        categoria = interaction.channel.category
        chan_name = f"farm-{user.name}".lower().replace(" ", "-")
        chan = await interaction.guild.create_text_channel(chan_name, category=categoria)
        ACTIVE_FARMS[user.id] = chan.id

        embed = discord.Embed(
            title=f"📁 Pasta de farm — {user.display_name}",
            description=f"{user.mention}, sua pasta foi aberta!\nUse os botões abaixo para enviar provas, ver metas e fechar.",
            color=discord.Color.green()
        )
        view = FarmTicketView(owner_id=user.id)
        await chan.send(embed=embed, view=view)
        await interaction.response.send_message(
            f"📁 Pasta criada: {chan.mention}", ephemeral=True
        )

        logs_ch = bot.get_channel(cfg.get("logs_channel_id"))
        if logs_ch:
            await logs_ch.send(f"🟢 Pasta criada: {chan.mention} (dono: {user.mention})")

class FarmTicketView(View):
    def __init__(self, owner_id: int):
        super().__init__(timeout=None)
        self.owner_id = owner_id

    @discord.ui.button(label="Fechar Pasta", style=discord.ButtonStyle.danger)
    async def close_ticket(self, interaction: discord.Interaction, button: Button):
        if interaction.user.id != self.owner_id and not interaction.user.guild_permissions.manage_channels:
            return await interaction.response.send_message("❌ Apenas o dono da pasta ou staff pode fechar.", ephemeral=True)
        chan = interaction.channel
        logs_ch = bot.get_channel(cfg.get("logs_channel_id"))
        if logs_ch:
            await logs_ch.send(f"🚫 Pasta fechada: {chan.name} (dono: <@{self.owner_id}>) por {interaction.user.mention}")
        ACTIVE_FARMS.pop(self.owner_id, None)
        try:
            await chan.delete()
        except Exception as e:
            await interaction.response.send_message(f"Erro ao deletar: {e}", ephemeral=True)

    @discord.ui.button(label="Ver Metas", style=discord.ButtonStyle.secondary)
    async def view_goals(self, interaction: discord.Interaction, button: Button):
        meta = cfg.get("meta", {})
        embed = discord.Embed(title="📌 Metas do Farm", color=discord.Color.blue())
        embed.add_field(name="Tipo", value=meta.get("tipo", " — "), inline=False)
        embed.add_field(name="Descrição", value=meta.get("descricao", " — "), inline=False)
        embed.add_field(name="Quantidade", value=str(meta.get("quantidade", 0)), inline=True)
        embed.add_field(name="Tipos aceitos", value=meta.get("tipos", " — "), inline=False)
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @discord.ui.button(label="Enviar Prova", style=discord.ButtonStyle.primary)
    async def submit_proof(self, interaction: discord.Interaction, button: Button):
        await interaction.response.send_message(
            "📎 Envie as imagens/provas **nesta pasta** como mensagem (arraste/solte). O sistema vai detectar automaticamente.",
            ephemeral=True
        )

class ApproveRejectView(View):
    def __init__(self, submission_id: str):
        super().__init__(timeout=None)
        self.submission_id = submission_id

    @discord.ui.button(label="✅ Aprovar", style=discord.ButtonStyle.green)
    async def approve(self, interaction: discord.Interaction, button: Button):
        data = submissions.get(self.submission_id)
        if not data:
            return await interaction.response.send_message("❌ Submissão não encontrada.", ephemeral=True)

        data["status"] = "aprovado"
        data["approved_by"] = interaction.user.id
        data["approved_at"] = datetime.utcnow().isoformat()
        save_submissions(submissions)

        user_channel = interaction.guild.get_channel(data["channel_id"])
        if user_channel:
            await user_channel.send(f"✅ Sua prova foi **aprovada** por {interaction.user.mention}")

        logs_ch = bot.get_channel(cfg.get("logs_channel_id"))
        if logs_ch:
            embed = discord.Embed(title="✅ Prova Aprovada", color=discord.Color.green())
            embed.add_field(name="Membro", value=f"<@{data['user_id']}>", inline=True)
            embed.add_field(name="Submission ID", value=self.submission_id, inline=True)
            embed.add_field(name="Aprovador", value=interaction.user.mention, inline=True)
            embed.timestamp = datetime.utcnow()
            await logs_ch.send(embed=embed)

        for child in self.children:
            child.disabled = True
        await interaction.message.edit(view=self)
        await interaction.response.send_message("✔️ Prova aprovada.", ephemeral=True)

    @discord.ui.button(label="❌ Reprovar", style=discord.ButtonStyle.red)
    async def reject(self, interaction: discord.Interaction, button: Button):
        data = submissions.get(self.submission_id)
        if not data:
            return await interaction.response.send_message("❌ Submissão não encontrada.", ephemeral=True)

        data["status"] = "rejeitado"
        data["rejected_by"] = interaction.user.id
        data["rejected_at"] = datetime.utcnow().isoformat()
        save_submissions(submissions)

        user_channel = interaction.guild.get_channel(data["channel_id"])
        if user_channel:
            await user_channel.send(f"❌ Sua prova foi **rejeitada** por {interaction.user.mention}")

        logs_ch = bot.get_channel(cfg.get("logs_channel_id"))
        if logs_ch:
            embed = discord.Embed(title="❌ Prova Rejeitada", color=discord.Color.red())
            embed.add_field(name="Membro", value=f"<@{data['user_id']}>", inline=True)
            embed.add_field(name="Submission ID", value=self.submission_id, inline=True)
            embed.add_field(name="Rejeitado por", value=interaction.user.mention, inline=True)
            embed.timestamp = datetime.utcnow()
            await logs_ch.send(embed=embed)

        for child in self.children:
            child.disabled = True
        await interaction.message.edit(view=self)
        await interaction.response.send_message("❌ Prova rejeitada.", ephemeral=True)

# ---------- on_message ----------
@bot.event
async def on_message(message: discord.Message):
    if message.author.bot:
        return

    if message.channel.name.startswith("farm-") and message.attachments:
        sub_id = f"sub_{int(datetime.utcnow().timestamp())}_{message.author.id}"
        att_urls = [a.url for a in message.attachments]

        submissions[sub_id] = {
            "user_id": message.author.id,
            "channel_id": message.channel.id,
            "attachments": att_urls,
            "message_id": message.id,
            "status": "pendente",
            "submitted_at": datetime.utcnow().isoformat()
        }
        save_submissions(submissions)

        approver_chan = discord.utils.get(message.guild.text_channels, name="🚓│aprovar-farm") \
                        or discord.utils.get(message.guild.text_channels, name="aprovar-farm")
        if approver_chan:
            embed = discord.Embed(title="📦 Nova Prova de Farm", color=discord.Color.gold())
            embed.add_field(name="Usuário", value=message.author.mention, inline=True)
            embed.add_field(name="Canal", value=message.channel.mention, inline=True)
            embed.add_field(name="Submission ID", value=sub_id, inline=True)
            for idx, url in enumerate(att_urls, start=1):
                embed.add_field(name=f"Anexo {idx}", value=url, inline=False)
            embed.timestamp = datetime.utcnow()
            await approver_chan.send(embed=embed, view=ApproveRejectView(sub_id))

        logs_ch = bot.get_channel(cfg.get("logs_channel_id"))
        if logs_ch:
            embed_logs = discord.Embed(title="📦 Prova Recebida", color=discord.Color.orange())
            embed_logs.add_field(name="Usuário", value=message.author.mention, inline=True)
            embed_logs.add_field(name="Canal", value=message.channel.mention, inline=True)
            embed_logs.add_field(name="Submission ID", value=sub_id, inline=True)
            for idx, url in enumerate(att_urls, start=1):
                embed_logs.add_field(name=f"Anexo {idx}", value=url, inline=False)
            embed_logs.timestamp = datetime.utcnow()
            await logs_ch.send(embed=embed_logs)

        await message.channel.send(f"✅ Prova recebida! ID {sub_id}. Aguarde parecer da equipe.", delete_after=25)

    await bot.process_commands(message)

# ---------- Slash Commands ----------
@bot.tree.command(name="setup_farm", description="Criar painel e canais de farm na categoria escolhida")
@app_commands.describe(categoria="Categoria onde os canais serão criados")
async def setup_farm(interaction: discord.Interaction, categoria: discord.CategoryChannel):
    if not interaction.user.guild_permissions.manage_guild:
        return await interaction.response.send_message("❌ Você precisa de permissão de **Gerenciar Servidor**.", ephemeral=True)

    await interaction.response.defer(ephemeral=True)
    guild = interaction.guild

    panel = await guild.create_text_channel("🚨│painel-farm", category=categoria)
    aprovar = await guild.create_text_channel("🚓│aprovar-farm", category=categoria)
    logs = await guild.create_text_channel("💼│farm-logs", category=categoria)
    cfg["logs_channel_id"] = logs.id
    save_config(cfg)

    embed = discord.Embed(
        title="🌾 Sistema de Farm",
        description="Clique no botão abaixo para abrir sua pasta de farm.",
        color=discord.Color.teal()
    )
    await panel.send(embed=embed, view=AbrirFarmButton())
    await interaction.followup.send(f"✅ Sistema criado:\n{panel.mention}\n{aprovar.mention}\n{logs.mention}", ephemeral=True)

@bot.tree.command(name="farm", description="Criar sua pasta de farm (ou dentro da categoria passada)")
@app_commands.describe(categoria="Categoria onde a pasta será criada (opcional)")
async def farm(interaction: discord.Interaction, categoria: discord.CategoryChannel = None):
    user = interaction.user
    if user.id in ACTIVE_FARMS:
        ch = interaction.guild.get_channel(ACTIVE_FARMS[user.id])
        if ch:
            return await interaction.response.send_message(f"⚠️ Você já tem uma pasta aberta: {ch.mention}", ephemeral=True)
        else:
            ACTIVE_FARMS.pop(user.id, None)

    category = categoria or interaction.channel.category
    chan_name = f"farm-{user.name}".lower().replace(" ", "-")
    chan = await interaction.guild.create_text_channel(chan_name, category=category)
    ACTIVE_FARMS[user.id] = chan.id

    embed = discord.Embed(
        title=f"📁 {user.display_name} • Pasta de farm",
        description=f"{user.mention}, essa é sua pasta de farm!\n\nUse **Enviar Prova** para enviar imagens/prints.\nUm gerente irá analisar suas provas.",
        color=discord.Color.dark_teal()
    )
    embed.set_footer(text=f"Abrido em {datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S')} UTC")
    view = FarmTicketView(owner_id=user.id)
    await chan.send(embed=embed, view=view)
    await interaction.response.send_message(f"📁 Pasta criada: {chan.mention}", ephemeral=True)

    logs_ch = bot.get_channel(cfg.get("logs_channel_id"))
    if logs_ch:
        await logs_ch.send(f"🟢 Pasta criada: {chan.mention} (dono: {user.mention})")

@bot.tree.command(name="configurar", description="Configurar aprovador/meta/logs")
@app_commands.describe(
    approver_role="Cargo que aprova provas (role)",
    tipo="Tipo de meta (Diária/Semanal/Fixa)",
    quantidade="Quantidade necessária",
    tipos="Tipos aceitos (vírgula separado)"
)
@app_commands.checks.has_permissions(administrator=True)
async def configurar(interaction: discord.Interaction, approver_role: discord.Role = None, tipo: str = None, quantidade: int = None, tipos: str = None):
    if approver_role:
        cfg["approver_role_id"] = approver_role.id
    if tipo:
        cfg["meta"]["tipo"] = tipo
    if quantidade is not None:
        cfg["meta"]["quantidade"] = quantidade
    if tipos:
        cfg["meta"]["tipos"] = tipos
    save_config(cfg)

    embed = discord.Embed(title="⚙️ Configurações atualizadas", color=discord.Color.green())
    embed.add_field(name="Cargo aprovador", value=f"<@&{cfg['approver_role_id']}>" if cfg.get("approver_role_id") else "Nenhum", inline=False)
    embed.add_field(name="Tipo meta", value=cfg["meta"]["tipo"], inline=True)
    embed.add_field(name="Quantidade", value=str(cfg["meta"]["quantidade"]), inline=True)
    embed.add_field(name="Tipos", value=cfg["meta"]["tipos"], inline=False)
    await interaction.response.send_message(embed=embed, ephemeral=True)

@bot.tree.command(name="verconfig", description="Ver configuração atual do sistema de farm")
async def verconfig(interaction: discord.Interaction):
    approver = f"<@&{cfg['approver_role_id']}>" if cfg.get("approver_role_id") else "—"
    logs = f"<#{cfg['logs_channel_id']}>" if cfg.get("logs_channel_id") else "—"
    meta = cfg.get("meta", {})
    embed = discord.Embed(title="⚙️ Configurações de Farm", color=discord.Color.blue())
    embed.add_field(name="Aprovador", value=approver, inline=False)
    embed.add_field(name="Logs", value=logs, inline=False)
    embed.add_field(name="Meta Tipo", value=meta.get("tipo", "—"), inline=True)
    embed.add_field(name="Meta Quantidade", value=str(meta.get("quantidade", 0)), inline=True)
    embed.add_field(name="Meta Tipos", value=meta.get("tipos", "—"), inline=False)
    await interaction.response.send_message(embed=embed, ephemeral=True)

# ---------- on_ready ----------
@bot.event
async def on_ready():
    global cfg, submissions
    cfg = load_config()
    submissions = load_submissions()
    print(f"Bot online: {bot.user} | Guilds: {len(bot.guilds)}")
    try:
        await bot.tree.sync()
        print("Slash commands sincronizados.")
    except Exception as e:
        print("Erro sync:", e)

# ---------- RUN ----------
if __name__ == "__main__":
    save_config(cfg)
    save_submissions(submissions)
bot.run(os.environ["DISCORD_TOKEN"])

