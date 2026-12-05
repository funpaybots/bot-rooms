# -*- coding: utf-8 -*-
"""Зимние забавы: ёлка сервера и снежки.

Ёлка: каждый человек раз в день вешает одну игрушку (в декабре). Все
игрушки копятся в общее дерево, у него есть прогресс до 100.
Снежки: /снежок @ник — бросок с шансом попадания, счёт попаданий и топ.
Обе забавы живут в сезоне 1 декабря — 14 января, данные года сбрасываются.
"""

from __future__ import annotations

import asyncio
import datetime
import logging
import os
import random
import time

import discord
from discord import app_commands
from discord.ext import commands

from storage import load, save
from version import BUILD
from cogs.newyear import in_season, season_year

log = logging.getLogger(__name__)

WINTER_FILE = "winter.json"

MSK = datetime.timezone(datetime.timedelta(hours=3))

TREE_COLOR = 0x2ECC71
SNOW_COLOR = 0x85C1E9

TREE_GOAL = 100
SNOW_DELETE_AFTER = 300
SNOW_COOLDOWN = 30.0
SNOW_HIT_CHANCE = 0.85

ORNAMENTS = [
    ("🎁", "Подарок"),
    ("⭐", "Звезда"),
    ("❄️", "Снежинка"),
    ("🔔", "Колокольчик"),
    ("🍬", "Конфета"),
    ("🕯️", "Свеча"),
    ("🧸", "Мишка"),
    ("🎈", "Шарик"),
]

ORNAMENT_CHOICES = [
    app_commands.Choice(name=f"{emoji} {label}", value=emoji)
    for emoji, label in ORNAMENTS
]

SNOW_HIT_LINES = (
    "{a} залепляет {b} снежком",
    "{a} попадает снежком прямо в {b}",
    "{a} запускает снежок в {b} и не промахивается",
)

SNOW_MISS_LINES = (
    "{a} запускает снежок в {b}, но промахивается",
    "{a} замахивается на {b}, а снежок улетает в сугроб",
    "{a} кидает снежок в {b}, но попадает в ёлку",
)


def _now() -> datetime.datetime:
    return datetime.datetime.now(MSK)


def progress_bar(done: int, total: int = TREE_GOAL, width: int = 10) -> str:
    """Полоска прогресса ёлки: ███░░░░░░░."""
    total = max(1, int(total))
    filled = max(0, min(width, int(int(done) / total * width)))
    return "█" * filled + "░" * (width - filled)


def tree_stats(tree: dict) -> tuple:
    """(всего игрушек, сколько человек участвовало)."""
    users = tree.get("users") or {}
    total = 0
    people = 0
    for row in users.values():
        count = int((row or {}).get("count") or 0)
        if count > 0:
            total += count
            people += 1
    return total, people


def top_tree(tree: dict, limit: int = 5) -> list:
    """Самые активные ёлочные мастера: [(user_id, count), ...]."""
    users = tree.get("users") or {}
    rows = []
    for uid, row in users.items():
        count = int((row or {}).get("count") or 0)
        if count > 0:
            rows.append((uid, count))
    rows.sort(key=lambda item: (-item[1], item[0]))
    return rows[:limit]


def top_snow(snow: dict, limit: int = 10) -> list:
    """Топ по попаданиям: [(user_id, hits), ...]."""
    given = snow.get("given") or {}
    rows = []
    for uid, hits in given.items():
        hits = int(hits or 0)
        if hits > 0:
            rows.append((uid, hits))
    rows.sort(key=lambda item: (-item[1], item[0]))
    return rows[:limit]


def hang_ornament(tree: dict, user_id: int, emoji: str, today: str, *, allow: bool = True) -> bool:
    """Повесить игрушку. False — сегодня уже вешал или ёлка закрыта."""
    uid = str(user_id)
    row = tree.setdefault("users", {}).setdefault(uid, {"count": 0, "last": ""})
    if not allow or row.get("last") == today:
        return False
    row["count"] = int(row.get("count") or 0) + 1
    row["last"] = today
    recent = tree.setdefault("recent", [])
    recent.append([uid, emoji])
    del recent[:-5]
    return True


def build_snow_embed(
    actor_name: str,
    target_name: str,
    hit: bool,
    *,
    actor_mention: str = "",
    target_mention: str = "",
) -> discord.Embed:
    """Эмбед броска снежка. Чистая сборка — удобно тестировать."""
    a = actor_mention or actor_name
    b = target_mention or target_name
    lines = SNOW_HIT_LINES if hit else SNOW_MISS_LINES
    embed = discord.Embed(
        title="❄️ Снежок",
        description=random.choice(lines).format(a=a, b=b),
        color=SNOW_COLOR,
    )
    embed.set_footer(text=f"❄️ Roet Deluxe · сборка {BUILD}")
    return embed


def _all() -> dict:
    data = load(WINTER_FILE, {})
    if not isinstance(data, dict):
        data = {}
    data.setdefault("tree", {})
    data.setdefault("snow", {})
    return data


def _tree(data: dict, guild_id: int, year: int) -> dict:
    g = data["tree"].setdefault(str(guild_id), {})
    if int(g.get("year") or 0) != year:
        g.clear()
        g["year"] = year
        g["users"] = {}
        g["recent"] = []
    g.setdefault("users", {})
    g.setdefault("recent", [])
    return g


def _snow(data: dict, guild_id: int, year: int) -> dict:
    g = data["snow"].setdefault(str(guild_id), {})
    if int(g.get("year") or 0) != year:
        g.clear()
        g["year"] = year
        g["given"] = {}
        g["received"] = {}
    g.setdefault("given", {})
    g.setdefault("received", {})
    return g


def _rp_disabled(guild_id: int, channel_id: int) -> bool:
    """Уважаем /рп-выкл: где РП выключены, снежки тоже не летают."""
    try:
        from cogs import rp

        return rp.is_disabled(guild_id, channel_id)
    except Exception:  # noqa: BLE001 - снежки не должны падать из-за РП
        return False


def _snow_image(actor, target, hit: bool = True) -> str:
    """Гифка под исход: попадание — полный клип, промах — только бросок."""
    try:
        from cogs import rp

        suffix = rp.pair_suffix(actor, target)
        name = "snowball.gif" if hit else "snowball_miss.gif"
        return rp.find_local_image(name, suffix)
    except Exception:  # noqa: BLE001
        return ""


class SnowReplyView(discord.ui.View):
    """Кнопка «Ответить снежком» — жмёт только получатель."""

    def __init__(self, cog: "Winter", actor, target):
        super().__init__(timeout=None)
        self.cog = cog
        self.actor = actor
        self.target = target

    @discord.ui.button(label="Ответить снежком", emoji="❄️", style=discord.ButtonStyle.primary)
    async def reply(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.target.id:
            await interaction.response.send_message(
                "Этот снежок не тебе, но порыв засчитан 🙂", ephemeral=True
            )
            return
        await self.cog._throw(interaction, self.actor)


class Winter(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self._lock = asyncio.Lock()
        self._snow_cd: dict = {}

    # ── Ёлка ─────────────────────────────────────────────────────────────────

    @app_commands.command(name="ёлка", description="Нарядить ёлку сервера 🎄")
    @app_commands.guild_only()
    @app_commands.describe(ornament="Какую игрушку повесить")
    @app_commands.choices(ornament=ORNAMENT_CHOICES)
    @app_commands.checks.cooldown(1, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def tree(self, interaction: discord.Interaction, ornament: app_commands.Choice[str] = None):
        now = _now()
        if not in_season(now):
            await interaction.response.send_message(
                "Ёлка появляется 1 декабря 🎄", ephemeral=True
            )
            return

        emoji = ornament.value if ornament is not None else random.choice(
            [item[0] for item in ORNAMENTS]
        )
        async with self._lock:
            data = _all()
            tree = _tree(data, interaction.guild.id, season_year(now))
            hung = hang_ornament(
                tree,
                interaction.user.id,
                emoji,
                now.strftime("%Y-%m-%d"),
                allow=now.month == 12,
            )
            if hung:
                save(WINTER_FILE, data)

        total, people = tree_stats(tree)
        mine = int((tree["users"].get(str(interaction.user.id)) or {}).get("count") or 0)

        if hung:
            head = f"Игрушка {emoji} заняла своё место! "
        elif now.month != 12:
            head = "Ёлка уже наряжена — новые игрушки будут в декабре. "
        else:
            head = "Сегодня игрушка уже повешена — приходи завтра. "

        if total >= TREE_GOAL:
            head += "Ёлка наряжена под завязку 🎉"
        description = (
            f"{head}\n\n"
            f"{progress_bar(total)} **{total}/{TREE_GOAL}**\n"
            f"Игрушек: **{total}** · Участников: **{people}**"
        )
        embed = discord.Embed(title="🎄 Ёлка сервера", color=TREE_COLOR, description=description)

        recent = tree.get("recent") or []
        if recent:
            lines = []
            for uid, em in reversed(recent):
                member = interaction.guild.get_member(int(uid))
                name = member.display_name if member else "кто-то"
                lines.append(f"{em} — {name}")
            embed.add_field(name="Последние игрушки", value="\n".join(lines), inline=False)

        leaders = top_tree(tree, 5)
        if leaders:
            lines = []
            for uid, count in leaders:
                member = interaction.guild.get_member(int(uid))
                name = member.display_name if member else "кто-то"
                lines.append(f"{name} — {count}")
            embed.add_field(name="Больше всех наряжали", value="\n".join(lines), inline=False)

        embed.add_field(name="Твои игрушки", value=str(mine), inline=True)
        embed.set_footer(text=f"сборка {BUILD} · /снежок — зимняя забава")
        await interaction.response.send_message(embed=embed)

    # ── Снежки ───────────────────────────────────────────────────────────────

    def _cooldown_left(self, guild_id: int, user_id: int) -> float:
        key = (guild_id, user_id)
        last = self._snow_cd.get(key)
        if last is None:
            return 0.0
        left = SNOW_COOLDOWN - (time.monotonic() - last)
        return left if left > 0 else 0.0

    async def _throw(self, interaction: discord.Interaction, target: discord.Member):
        now = _now()
        if not in_season(now):
            await interaction.response.send_message(
                "Снежки летают с 1 декабря по 14 января ❄️", ephemeral=True
            )
            return
        if interaction.guild_id is None:
            await interaction.response.send_message("Снежки только на сервере 🙂", ephemeral=True)
            return
        if interaction.channel_id is not None and _rp_disabled(
            interaction.guild_id, interaction.channel_id
        ):
            await interaction.response.send_message(
                "В этом канале зимние забавы выключены.", ephemeral=True
            )
            return
        if getattr(target, "bot", False):
            await interaction.response.send_message(
                "Боты не мёрзнут — кидай в человека.", ephemeral=True
            )
            return
        if target.id == interaction.user.id:
            await interaction.response.send_message(
                "В себя снежком — только в особых случаях.", ephemeral=True
            )
            return

        left = self._cooldown_left(interaction.guild_id, interaction.user.id)
        if left > 0:
            await interaction.response.send_message(
                f"Снежок ещё лепится: {left:.0f} с.", ephemeral=True
            )
            return
        self._snow_cd[(interaction.guild_id, interaction.user.id)] = time.monotonic()

        hit = random.random() < SNOW_HIT_CHANCE
        if hit:
            async with self._lock:
                data = _all()
                snow = _snow(data, interaction.guild_id, season_year(now))
                uid = str(interaction.user.id)
                tid = str(target.id)
                snow["given"][uid] = int(snow["given"].get(uid) or 0) + 1
                snow["received"][tid] = int(snow["received"].get(tid) or 0) + 1
                save(WINTER_FILE, data)

        embed = build_snow_embed(
            interaction.user.display_name,
            target.display_name,
            hit,
            actor_mention=interaction.user.mention,
            target_mention=target.mention,
        )
        mentions = discord.AllowedMentions(
            users=[interaction.user, target], everyone=False
        )
        view = SnowReplyView(self, interaction.user, target)

        path = _snow_image(interaction.user, target, hit)
        if path:
            name = os.path.basename(path)
            embed.set_image(url=f"attachment://{name}")
            await interaction.response.send_message(
                embed=embed,
                file=discord.File(path, filename=name),
                delete_after=SNOW_DELETE_AFTER,
                allowed_mentions=mentions,
                view=view,
            )
            return

        # Нет локальной гифки — отправляем без картинки. Чужой «bonk» из API
        # к снежкам отношения не имеет, поэтому фолбэк убран совсем.
        await interaction.response.send_message(
            embed=embed,
            delete_after=SNOW_DELETE_AFTER,
            allowed_mentions=mentions,
            view=view,
        )

    @app_commands.command(name="снежок", description="Зарядить снежком в кого-то ❄️")
    @app_commands.guild_only()
    @app_commands.describe(user="В кого кинуть")
    @app_commands.checks.cooldown(1, 3.0, key=lambda i: (i.guild_id, i.user.id))
    async def snowball(self, interaction: discord.Interaction, user: discord.Member):
        await self._throw(interaction, user)

    @app_commands.command(name="снежки", description="Топ снежковой битвы ❄️")
    @app_commands.guild_only()
    @app_commands.checks.cooldown(1, 5.0, key=lambda i: (i.guild_id, i.user.id))
    async def snow_top(self, interaction: discord.Interaction):
        now = _now()
        data = _all()
        snow = _snow(data, interaction.guild.id, season_year(now))
        leaders = top_snow(snow, 10)

        if leaders:
            lines = []
            for place, (uid, hits) in enumerate(leaders, start=1):
                member = interaction.guild.get_member(int(uid))
                name = member.display_name if member else "кто-то"
                lines.append(f"**{place}.** {name} — {hits}")
            description = "\n".join(lines)
        else:
            description = "Пока никто не попал снежком. Начни: `/снежок @ник`"

        uid = str(interaction.user.id)
        mine = int(snow["given"].get(uid) or 0)
        got = int(snow["received"].get(uid) or 0)
        embed = discord.Embed(
            title="❄️ Снежковая битва",
            color=SNOW_COLOR,
            description=description,
        )
        embed.add_field(name="Ты попал", value=str(mine), inline=True)
        embed.add_field(name="В тебя попали", value=str(got), inline=True)
        embed.set_footer(text=f"сезон {season_year(now)} · сборка {BUILD}")
        await interaction.response.send_message(embed=embed)

    # ── Ошибки ───────────────────────────────────────────────────────────────

    async def cog_app_command_error(self, interaction: discord.Interaction, error):
        if isinstance(error, app_commands.CommandOnCooldown):
            msg = f"Снежки подождут {error.retry_after:.0f} с."
        elif isinstance(error, app_commands.MissingPermissions):
            msg = "Не хватает прав."
        else:
            log.error("Ошибка зимней команды", exc_info=error)
            msg = "Что-то пошло не так — попробуй ещё раз."
        if interaction.response.is_done():
            await interaction.followup.send(msg, ephemeral=True)
        else:
            await interaction.response.send_message(msg, ephemeral=True)


async def setup(bot: commands.Bot):
    await bot.add_cog(Winter(bot))
