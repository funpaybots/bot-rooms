# -*- coding: utf-8 -*-
"""Новогодний ивент: адвент-календарь, отсчёт в статусе и поздравление.

Всё выключается через /setup_newyear enabled:False. Роли-призы бот создаёт
сам и снимает после 14 января.
"""

from __future__ import annotations

import asyncio
import datetime
import logging

import discord
from discord import app_commands
from discord.ext import commands, tasks

from storage import load, save
from treats import TREAT_ORDER, TREATS
from version import BUILD

log = logging.getLogger(__name__)

NEWYEAR_FILE = "newyear.json"

MSK = datetime.timezone(datetime.timedelta(hours=3))

COLOR = 0xA9C9FF

# Детерминированные призы: день 31 — особый, каждый 4-й день — роль.
ROLE_PRIZES = [
    ("🎄 Ёлочка", 0x2ECC71),
    ("❄️ Снежинка", 0x85C1E9),
    ("🎁 Подарок", 0xE74C3C),
    ("☃️ Снеговик", 0xFFFFFF),
]

STAR_PRIZE = ("🌟 Звезда бала", 0xFFD700)


def _now() -> datetime.datetime:
    return datetime.datetime.now(MSK)


def advent_day(now: datetime.datetime) -> int | None:
    """Номер доступного окна: только в декабре."""
    return now.day if now.month == 12 else None


def countdown_days(now: datetime.datetime) -> int:
    """Сколько дней до 1 января следующего года (для декабря)."""
    target = datetime.datetime(now.year + 1, 1, 1, tzinfo=now.tzinfo)
    return max(0, (target.date() - now.date()).days)


def _text_days_before(day: int) -> int:
    """Сколько текстовых окон выпало с 1-го по этот день (роли не считаем)."""
    return day - day // 4


def prize_for_day(day: int) -> dict:
    """Приз за окно. Детерминированно — честно и тестируемо."""
    if day == 31:
        name, color = STAR_PRIZE
        return {"kind": "role", "name": name, "color": color}
    if day % 4 == 0:
        name, color = ROLE_PRIZES[(day // 4 - 1) % len(ROLE_PRIZES)]
        return {"kind": "role", "name": name, "color": color}
    key = TREAT_ORDER[(_text_days_before(day) - 1) % len(TREAT_ORDER)]
    return {"kind": "text", "treat": key, "text": TREATS[key]["text"]}


def _all() -> dict:
    data = load(NEWYEAR_FILE, {})
    if not isinstance(data, dict):
        data = {}
    data.setdefault("guilds", {})
    data.setdefault("claims", {})
    data.setdefault("roles", {})
    return data


def _gcfg(data: dict, guild_id: int) -> dict:
    data.setdefault("guilds", {})
    return data["guilds"].setdefault(str(guild_id), {})


def _claims(data: dict, guild_id: int, year: int) -> dict:
    """Окна текущего года. При смене года календарь обнуляется."""
    c = data["claims"].setdefault(str(guild_id), {})
    if int(c.get("year") or 0) != year:
        c.clear()
        c["year"] = year
        c["users"] = {}
    c.setdefault("users", {})
    return c


def in_season(now: datetime.datetime | None = None) -> bool:
    """Новогоднее меню живёт с 1 декабря по 14 января включительно."""
    now = now or _now()
    return now.month == 12 or (now.month == 1 and now.day <= 14)


def season_year(now: datetime.datetime | None = None) -> int:
    """Год адвента: в январе это ещё прошлый декабрь."""
    now = now or _now()
    return now.year if now.month == 12 else now.year - 1


def treats_from_days(days) -> set:
    """Какие угощения открыты по списку дней календаря."""
    result = set()
    for day in days or []:
        if isinstance(day, int) and 1 <= day <= 31:
            prize = prize_for_day(day)
            if prize.get("kind") == "text":
                result.add(prize["treat"])
    return result


def user_treats(guild_id: int, user_id: int, now: datetime.datetime | None = None) -> set:
    """Угощения, открытые человеком в текущем сезоне. Пусто — меню закрыто."""
    now = now or _now()
    if not in_season(now):
        return set()
    data = _all()
    claims = data["claims"].get(str(guild_id)) or {}
    if int(claims.get("year") or 0) != season_year(now):
        return set()
    return treats_from_days((claims.get("users") or {}).get(str(user_id)) or [])


class NewYear(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self._last_presence: str | None = None
        # Чтение-правка-запись newyear.json не должна пересекаться между людьми.
        self._lock = asyncio.Lock()

    async def cog_unload(self):
        self._tick.cancel()

    @commands.Cog.listener()
    async def on_ready(self):
        # Как в rooms.py: старт после реального подключения, реконнект не плодит задачи.
        if not self._tick.is_running():
            self._tick.start()

    # ── Адвент ───────────────────────────────────────────────────────────────

    async def _ensure_role(self, guild: discord.Guild, name: str, color: int, data: dict):
        role = discord.utils.get(guild.roles, name=name)
        if role is not None:
            data["roles"].setdefault(str(guild.id), {})[name] = role.id
            return role
        try:
            role = await guild.create_role(
                name=name,
                color=discord.Color(color),
                reason="Новогодний адвент",
            )
        except discord.HTTPException:
            log.exception("Не смог создать роль приза %s", name)
            return None
        data["roles"].setdefault(str(guild.id), {})[name] = role.id
        return role

    @app_commands.command(name="advent", description="Открыть окно новогоднего календаря 🎄")
    @app_commands.guild_only()
    @app_commands.checks.cooldown(1, 3.0, key=lambda i: (i.guild_id, i.user.id))
    async def advent(self, interaction: discord.Interaction):
        async with self._lock:
            now = _now()
            today = advent_day(now)
            if today is None:
                await interaction.response.send_message(
                    "Календарь работает весь декабрь 🎄", ephemeral=True
                )
                return
            data = _all()
            claims = _claims(data, interaction.guild.id, now.year)
            uid = str(interaction.user.id)
            done = set(claims["users"].get(uid, []))
            day = next((d for d in range(1, today + 1) if d not in done), None)
            if day is None:
                await interaction.response.send_message(
                    "Все доступные окна уже открыты — приходи завтра 🎁", ephemeral=True
                )
                return

            prize = prize_for_day(day)
            if prize["kind"] == "role":
                role = await self._ensure_role(
                    interaction.guild, prize["name"], prize["color"], data
                )
                if role is not None:
                    try:
                        await interaction.user.add_roles(role, reason="Новогодний адвент")
                    except discord.HTTPException:
                        log.exception("Не смог выдать роль приза %s", prize["name"])
                text = f"Окно **{day}** открыто! Приз: {prize['name']} 🎉"
            else:
                label = TREATS[prize["treat"]]["label"]
                text = (
                    f"Окно **{day}** открыто! Приз: {prize['text']}\n\n"
                    f"Теперь это можно подарить: `/угостить @ник` → «{label}»"
                )

            done.add(day)
            claims["users"][uid] = sorted(done)
            save(NEWYEAR_FILE, data)
            await interaction.response.send_message(text, ephemeral=True)

    # ── Настройка ────────────────────────────────────────────────────────────

    @app_commands.command(name="setup_newyear", description="Настроить новогодний ивент 🎄")
    @app_commands.guild_only()
    @app_commands.describe(
        channel="Канал для поздравления в новогоднюю ночь",
        enabled="Включить или выключить ивент",
        ping_everyone="Пинговать @everyone в поздравлении",
    )
    @app_commands.checks.has_permissions(administrator=True)
    async def setup_newyear(
        self,
        interaction: discord.Interaction,
        channel: discord.TextChannel = None,
        enabled: bool = None,
        ping_everyone: bool = None,
    ):
        data = _all()
        cfg = _gcfg(data, interaction.guild.id)
        if channel is not None:
            cfg["channel_id"] = channel.id
            if enabled is None:
                enabled = True
        if enabled is not None:
            cfg["enabled"] = bool(enabled)
        if ping_everyone is not None:
            cfg["ping"] = bool(ping_everyone)
        save(NEWYEAR_FILE, data)

        ch = interaction.guild.get_channel(int(cfg.get("channel_id") or 0))
        state = "включён" if cfg.get("enabled") else "выключен"
        embed = discord.Embed(
            title="🎄 Новогодний ивент",
            color=COLOR,
            description=(
                f"Статус: **{state}**\n"
                f"Канал поздравления: {ch.mention if ch else '—'}\n"
                f"Пинг @everyone: {'да' if cfg.get('ping') else 'нет'}"
            ),
        )
        embed.set_footer(text=f"Адвент: /advent · сборка {BUILD}")
        await interaction.response.send_message(embed=embed, ephemeral=True)

    # ── Ошибки ───────────────────────────────────────────────────────────────

    async def cog_app_command_error(self, interaction: discord.Interaction, error):
        if isinstance(error, app_commands.CommandOnCooldown):
            msg = f"Рано 🙂 Подожди {error.retry_after:.1f} с."
        elif isinstance(error, app_commands.MissingPermissions):
            msg = "Нужны права администратора."
        else:
            log.error("Ошибка новогодней команды", exc_info=error)
            msg = "Что-то пошло не так — попробуй ещё раз."
        if interaction.response.is_done():
            await interaction.followup.send(msg, ephemeral=True)
        else:
            await interaction.response.send_message(msg, ephemeral=True)

    # ── Фоновые задачи ───────────────────────────────────────────────────────

    @tasks.loop(hours=1)
    async def _tick(self):
        try:
            now = _now()
            await self._update_presence(now)
            await self._maybe_greet(now)
            await self._maybe_cleanup(now)
        except Exception:
            log.exception("Новогодний тик упал")

    @_tick.before_loop
    async def _before_tick(self):
        await self.bot.wait_until_ready()

    async def _update_presence(self, now: datetime.datetime):
        if now.month == 12:
            text = f"⏳ до НГ: {countdown_days(now)} дн."
        elif now.month == 1 and now.day <= 14:
            text = "🎄 С Новым годом!"
        else:
            # Праздники кончились — убираем статус, иначе он висит до перезапуска.
            if self._last_presence is not None:
                self._last_presence = None
                await self.bot.change_presence(activity=None)
            return
        if text == self._last_presence:
            return
        self._last_presence = text
        await self.bot.change_presence(
            activity=discord.Activity(type=discord.ActivityType.watching, name=text)
        )

    async def _maybe_greet(self, now: datetime.datetime):
        if not (now.month == 1 and now.day == 1):
            return
        for guild in self.bot.guilds:
            data = _all()
            cfg = _gcfg(data, guild.id)
            if not cfg.get("enabled") or not cfg.get("channel_id"):
                continue
            if int(cfg.get("greeted") or 0) == now.year:
                continue
            ch = guild.get_channel(int(cfg["channel_id"]))
            if ch is None:
                continue
            embed = discord.Embed(
                title="🎄 С Новым годом!",
                description=(
                    f"**{guild.name}**, с новым годом!\n\n"
                    "Пусть новый год будет добрее, комнаты — теплее, "
                    "а друзья — рядом. Спасибо, что вы здесь 💜"
                ),
                color=COLOR,
            )
            embed.set_footer(text=f"Сборка {BUILD}")
            try:
                await ch.send(
                    content="@everyone" if cfg.get("ping") else None,
                    embed=embed,
                    allowed_mentions=discord.AllowedMentions(everyone=bool(cfg.get("ping"))),
                )
            except discord.HTTPException:
                log.exception("Не смог поздравить сервер %s", guild.id)
                continue
            cfg["greeted"] = now.year
            save(NEWYEAR_FILE, data)

    async def _maybe_cleanup(self, now: datetime.datetime):
        if not ((now.month == 1 and now.day >= 14) or now.month >= 2):
            return
        data = _all()
        changed = False
        for gid, roles in list(data["roles"].items()):
            guild = self.bot.get_guild(int(gid))
            if guild is None:
                continue
            for name, rid in list(roles.items()):
                role = guild.get_role(int(rid))
                if role is None:
                    roles.pop(name, None)
                    changed = True
                    continue
                for member in list(role.members):
                    try:
                        await member.remove_roles(role, reason="Новогодний ивент окончен")
                    except discord.HTTPException:
                        pass
                try:
                    await role.delete(reason="Новогодний ивент окончен")
                except discord.HTTPException:
                    continue
                roles.pop(name, None)
                changed = True
            if not roles:
                data["roles"].pop(gid, None)
        if changed:
            save(NEWYEAR_FILE, data)


async def setup(bot: commands.Bot):
    await bot.add_cog(NewYear(bot))
