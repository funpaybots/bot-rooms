# -*- coding: utf-8 -*-
"""Шёпот: тизеры квеста «Кто украл подарки».

Команда /шёпот выдаёт записи досье по мере приближения старта: чем ближе
дата, тем больше известно. Полной разгадки здесь нет — только намёки,
чтобы люди сами начали гадать. Всё выключается удалением кога из bot.py.
"""

from __future__ import annotations

import datetime
import logging

import discord
from discord import app_commands
from discord.ext import commands

from storage import load, save
from version import BUILD

log = logging.getLogger(__name__)

TEASER_FILE = "teaser.json"

MSK = datetime.timezone(datetime.timedelta(hours=3))

TEASER_COLOR = 0x6C5CE7
COOLDOWN = 600.0

# Старт квеста: первая улика. Сдвинуть даты — поменять одну строку.
QUEST_START = datetime.datetime(2026, 12, 13, 19, 0, tzinfo=MSK)

# За сколько дней до старта открывается запись. Порядок — от первой к финалу.
OFFSETS = (7, 6, 5, 4, 3, 2, 1, 0)

RECORDS = (
    "В кладовой Roet Deluxe кто-то побывал ночью. Мешок с подарками на месте, "
    "но пыль на полке потревожена, а на полу остались следы.",
    "Снеговик-сторож клянётся, что никого не видел. Но вместо носа у него "
    "теперь морковка из кладовой.",
    "Гном-кладовщик потерял ключ. Нашёл его в кармане Эльфа-стажёра. Эльф "
    "говорит, что ключ ему «подбросили».",
    "Снегурочка видела, как кто-то маленький уходил в сторону приюта. Олень "
    "молчит — то ли не знает, то ли знает слишком много.",
    "Дед Мороз проверил списки. Двух детей в них не оказалось. Кто-то об "
    "этом знал заранее.",
    "Олень наконец заговорил: ночью он вёз сани не в гараж, а к приюту. "
    "Говорит — «просили не рассказывать».",
    "В кладовой нашли записку детским почерком: «Спасибо, что не забыли». "
    "Подписи нет.",
    "Сегодня в 19:00 — первая улика. Восемь дней шёпота позади, впереди "
    "два акта, восемь улик и развязка 31-го. Следи за каналом.",
)


def _now() -> datetime.datetime:
    return datetime.datetime.now(MSK)


def days_until(now: datetime.datetime | None = None) -> int:
    """Сколько календарных дней осталось до первой улики."""
    now = now or _now()
    return (QUEST_START.date() - now.date()).days


def opened(now: datetime.datetime | None = None) -> int:
    """Сколько записей досье уже доступно."""
    left = days_until(now)
    return sum(1 for offset in OFFSETS if left <= offset)


def next_record_date(now: datetime.datetime | None = None) -> datetime.date | None:
    """Дата следующей закрытой записи или None, если открыты все."""
    count = opened(now)
    if count >= len(OFFSETS):
        return None
    return QUEST_START.date() - datetime.timedelta(days=OFFSETS[count])


def _fmt(day: datetime.date) -> str:
    return day.strftime("%d.%m")


def build_teaser_embed(
    now: datetime.datetime | None = None, heard: int = 0
) -> discord.Embed:
    """Эмбед с последней открытой записью. Чистая сборка — удобно тестировать."""
    now = now or _now()
    count = opened(now)
    nxt = next_record_date(now)

    if count <= 0:
        when = _fmt(nxt) if nxt else "скоро"
        embed = discord.Embed(
            title="🕯️ Шёпот",
            color=TEASER_COLOR,
            description=(
                f"Пока тихо. Первая запись откроется {when}.\n"
                "А пока — присматривайся к кладовой."
            ),
        )
    else:
        embed = discord.Embed(
            title=f"🕯️ Шёпот · {count}/{len(RECORDS)}",
            color=TEASER_COLOR,
            description=RECORDS[count - 1],
        )
        embed.add_field(name="Уже слышали", value=str(int(heard)), inline=True)
        if nxt:
            embed.add_field(name="Следующая запись", value=_fmt(nxt), inline=True)
        else:
            embed.add_field(name="Дело", value="Передано детективам", inline=True)

    embed.set_footer(text=f"сборка {BUILD} · тизер квеста «Кто украл подарки»")
    return embed


def _all() -> dict:
    data = load(TEASER_FILE, {})
    if not isinstance(data, dict):
        data = {}
    data.setdefault("heard", {})
    return data


def heard_count(data: dict, guild_id: int) -> int:
    return len((data.get("heard") or {}).get(str(guild_id)) or [])


def mark_heard(data: dict, guild_id: int, user_id: int) -> bool:
    """Запомнить, что человек слышал шёпот. False — уже слышал раньше."""
    heard = data.setdefault("heard", {}).setdefault(str(guild_id), [])
    uid = str(user_id)
    if uid in heard:
        return False
    heard.append(uid)
    return True


class Teaser(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @app_commands.command(name="шёпот", description="Слухи о том, что скоро произойдёт 🕯️")
    @app_commands.guild_only()
    @app_commands.checks.cooldown(1, COOLDOWN, key=lambda i: (i.guild_id, i.user.id))
    async def whisper(self, interaction: discord.Interaction):
        data = _all()
        fresh = mark_heard(data, interaction.guild_id, interaction.user.id)
        if fresh:
            save(TEASER_FILE, data)

        embed = build_teaser_embed(heard=heard_count(data, interaction.guild_id))
        await interaction.response.send_message(embed=embed, ephemeral=True)

    async def cog_app_command_error(self, interaction: discord.Interaction, error):
        if isinstance(error, app_commands.CommandOnCooldown):
            msg = f"Шёпот стихает. Попробуй через {error.retry_after:.0f} с."
        else:
            log.error("Ошибка команды шёпот", exc_info=error)
            msg = "Что-то пошло не так — попробуй ещё раз."
        if interaction.response.is_done():
            await interaction.followup.send(msg, ephemeral=True)
        else:
            await interaction.response.send_message(msg, ephemeral=True)


async def setup(bot: commands.Bot):
    await bot.add_cog(Teaser(bot))
