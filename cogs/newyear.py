# -*- coding: utf-8 -*-
"""Новогодний ивент: адвент-календарь, отсчёт в статусе и поздравление.

Всё выключается через /setup_newyear enabled:False. Роли-призы бот создаёт
сам и снимает после 14 января.
"""

from __future__ import annotations

import asyncio
import datetime
import io
import logging
import math
import os
import random
import re

import discord
from discord import app_commands
from discord.ext import commands, tasks

from storage import load, save
from treats import TREAT_ORDER, TREATS
from version import BUILD

log = logging.getLogger(__name__)

NEWYEAR_FILE = "newyear.json"

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FONT_BOLD = os.path.join(BASE_DIR, "assets", "fonts", "PT_Serif-Bold.ttf")
FONT_REGULAR = os.path.join(BASE_DIR, "assets", "fonts", "PT_Serif-Regular.ttf")

MSK = datetime.timezone(datetime.timedelta(hours=3))

COLOR = 0xA9C9FF

GOLD = 0xD4AF37
GOLD_RGB = (212, 175, 55)
SNOW = 0xE8F1FF

# Короткие подписи под иконкой в открытом окне.
SHORT_LABELS = {
    "cocoa": "какао",
    "mandarin": "мандаринка",
    "snowball": "снежок",
    "cookie": "печенька",
    "plaid": "плед",
    "silence": "тишина",
    "olivier": "оливье",
    "sparkler": "бенгальский",
}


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


def calendar_state(day: int, opened, today: int) -> str:
    """Состояние окна: opened / available / future."""
    opened = set(opened or ())
    if day in opened:
        return "opened"
    if day > today:
        return "future"
    return "available"


def _hex_rgb(value: int) -> tuple:
    return ((value >> 16) & 255, (value >> 8) & 255, value & 255)


def _clean_guild(name: str, limit: int = 28) -> str:
    """Имя сервера без эмодзи — шрифт их не нарисует."""
    cleaned = re.sub(r"[^\w\s\-.,'()!]", "", name or "", flags=re.UNICODE).strip()
    return (cleaned or "Night Cat")[:limit]


def _shorten(text: str, font, limit: int) -> str:
    """Обрезаем подпись по ширине с многоточием."""
    if font.getlength(text) <= limit:
        return text
    while text and font.getlength(text + "…") > limit:
        text = text[:-1]
    return text + "…"


def _snowflake(d, x, y, r, color):
    for angle in range(0, 360, 60):
        rad = math.radians(angle)
        d.line(
            [(x, y), (x + math.cos(rad) * r, y + math.sin(rad) * r)],
            fill=color,
            width=1,
        )


def _star(d, cx, cy, r, fill, outline=None, points: int = 5):
    coords = []
    for index in range(points * 2):
        angle = -math.pi / 2 + index * math.pi / points
        radius = r if index % 2 == 0 else r * 0.44
        coords.append((cx + math.cos(angle) * radius, cy + math.sin(angle) * radius))
    d.polygon(coords, fill=fill, outline=outline)


def _gift(d, cx, cy, s, color):
    """Подарок: коробка, крышка и лента цветом приза."""
    box = [cx - s, cy - s * 0.35, cx + s, cy + s]
    d.rounded_rectangle(box, radius=max(2, int(s * 0.14)), fill=(30, 26, 20), outline=color, width=2)
    lid = [cx - s * 1.1, cy - s * 0.72, cx + s * 1.1, cy - s * 0.28]
    d.rounded_rectangle(lid, radius=max(2, int(s * 0.12)), fill=(44, 34, 22), outline=color, width=2)
    d.rectangle([cx - s * 0.16, cy - s * 0.72, cx + s * 0.16, cy + s], fill=color)
    # бант: два треугольника-лепестка
    d.polygon(
        [(cx - 1, cy - s * 0.7), (cx - s * 0.62, cy - s * 1.06), (cx - s * 0.5, cy - s * 0.6)],
        fill=color,
    )
    d.polygon(
        [(cx + 1, cy - s * 0.7), (cx + s * 0.62, cy - s * 1.06), (cx + s * 0.5, cy - s * 0.6)],
        fill=color,
    )


def _lock(d, cx, cy, s, color):
    d.arc(
        [cx - s * 0.52, cy - s * 1.15, cx + s * 0.52, cy + s * 0.15],
        180,
        360,
        fill=color,
        width=2,
    )
    d.rounded_rectangle(
        [cx - s * 0.62, cy - s * 0.2, cx + s * 0.62, cy + s * 0.85],
        radius=3,
        fill=(18, 25, 44),
        outline=color,
        width=2,
    )
    d.ellipse([cx - s * 0.12, cy + s * 0.1, cx + s * 0.12, cy + s * 0.36], fill=color)


def make_calendar_image(
    today: int,
    opened,
    guild_name: str = "Night Cat",
    year: int = 2026,
) -> io.BytesIO:
    """Адвент-календарь картинкой: 31 окно, открытые горят золотом."""
    from PIL import Image, ImageDraw, ImageFont

    opened = sorted({int(day) for day in (opened or ()) if 1 <= int(day) <= 31})
    width, height = 960, 672
    image = Image.new("RGB", (width, height), (9, 14, 30))
    draw = ImageDraw.Draw(image)

    for y in range(height):
        t = y / height
        draw.line(
            [(0, y), (width, y)],
            fill=(int(9 + 17 * t), int(14 + 24 * t), int(30 + 44 * t)),
        )

    draw.rectangle([14, 14, width - 14, height - 14], outline=GOLD_RGB, width=2)
    draw.rectangle([22, 22, width - 22, height - 22], outline=(90, 105, 145), width=1)

    rnd = random.Random(2026)
    for _ in range(46):
        _snowflake(
            draw,
            rnd.uniform(30, width - 30),
            rnd.uniform(30, height - 30),
            rnd.uniform(2.0, 5.0),
            (52, 68, 104),
        )

    title_font = ImageFont.truetype(FONT_BOLD, 40)
    sub_font = ImageFont.truetype(FONT_REGULAR, 19)
    small_font = ImageFont.truetype(FONT_REGULAR, 15)
    count_font = ImageFont.truetype(FONT_BOLD, 26)
    day_font = ImageFont.truetype(FONT_BOLD, 20)
    label_font = ImageFont.truetype(FONT_REGULAR, 12)
    hint_font = ImageFont.truetype(FONT_REGULAR, 11)

    draw.text((60, 52), "АДВЕНТ", font=title_font, fill=GOLD_RGB, anchor="lm")
    draw.text(
        (60, 88),
        f"{_clean_guild(guild_name)} · декабрь {year}",
        font=sub_font,
        fill=(150, 168, 200),
        anchor="lm",
    )
    draw.text(
        (width - 60, 52),
        f"открыто {len(opened)} / 31",
        font=count_font,
        fill=(232, 240, 252),
        anchor="rm",
    )
    draw.text(
        (width - 60, 88),
        "одно окно в день",
        font=small_font,
        fill=(120, 136, 170),
        anchor="rm",
    )

    bar_x0, bar_x1, bar_y = 60, width - 60, 104
    draw.rounded_rectangle([bar_x0, bar_y, bar_x1, bar_y + 8], radius=4, fill=(26, 35, 58))
    filled = int((bar_x1 - bar_x0) * len(opened) / 31)
    if filled > 0:
        draw.rounded_rectangle(
            [bar_x0, bar_y, bar_x0 + max(8, filled), bar_y + 8],
            radius=4,
            fill=GOLD_RGB,
        )

    cols, cw, ch, gap = 7, 110, 86, 12
    x0 = (width - (cols * cw + (cols - 1) * gap)) // 2
    y0 = 134

    for index in range(31):
        day = index + 1
        col, row = index % cols, index // cols
        row_days = min(cols, 31 - row * cols)
        offset = (cols - row_days) * (cw + gap) // 2
        x = x0 + offset + col * (cw + gap)
        y = y0 + row * (ch + gap)
        state = calendar_state(day, opened, today)

        if state == "opened":
            day31 = day == 31
            fill = (46, 38, 16) if day31 else (38, 32, 20)
            draw.rounded_rectangle(
                [x, y, x + cw, y + ch], radius=14, fill=fill, outline=GOLD_RGB, width=2
            )
            if day31:
                draw.rounded_rectangle(
                    [x + 4, y + 4, x + cw - 4, y + ch - 4],
                    radius=11,
                    outline=GOLD_RGB,
                    width=1,
                )
            day_color = (240, 214, 140)
        elif state == "available":
            draw.rounded_rectangle(
                [x - 2, y - 2, x + cw + 2, y + ch + 2],
                radius=16,
                outline=(58, 84, 140),
                width=1,
            )
            draw.rounded_rectangle(
                [x, y, x + cw, y + ch],
                radius=14,
                fill=(20, 31, 62),
                outline=(140, 178, 240),
                width=2,
            )
            day_color = (225, 236, 252)
        else:
            draw.rounded_rectangle(
                [x, y, x + cw, y + ch],
                radius=14,
                fill=(13, 19, 36),
                outline=(31, 42, 68),
                width=1,
            )
            day_color = (78, 92, 122)

        if day == 31 and state != "opened":
            draw.rounded_rectangle(
                [x + 4, y + 4, x + cw - 4, y + ch - 4],
                radius=11,
                outline=(96, 84, 46),
                width=1,
            )

        draw.text((x + 11, y + 9), str(day), font=day_font, fill=day_color, anchor="la")

        cx, cy = x + cw / 2, y + ch / 2 + 2
        if state == "opened":
            prize = prize_for_day(day)
            if prize["kind"] == "role":
                color = _hex_rgb(prize["color"])
                radius = 26 if day == 31 else 20
                _star(draw, cx, cy - 2, radius, color, outline=(20, 16, 8))
                name = prize["name"].split(" ", 1)[-1]
            else:
                color = _hex_rgb(TREATS[prize["treat"]]["color"])
                _gift(draw, cx, cy - 4, 20, color)
                name = SHORT_LABELS.get(prize["treat"], "приз")
            draw.text(
                (cx, y + ch - 12),
                _shorten(name, label_font, cw - 20),
                font=label_font,
                fill=(206, 196, 166),
                anchor="ms",
            )
        elif state == "available":
            _star(draw, cx, cy - 4, 13, (140, 178, 240))
            draw.text(
                (cx, y + ch - 11),
                "открыть",
                font=hint_font,
                fill=(170, 200, 245),
                anchor="ms",
            )
        else:
            _lock(draw, cx, cy - 6, 14, (46, 60, 92))

    draw.text(
        (60, height - 34),
        f"сборка {BUILD}",
        font=small_font,
        fill=(110, 126, 158),
        anchor="lm",
    )
    draw.text(
        (width - 60, height - 34),
        "окна открываются по одному в день",
        font=small_font,
        fill=(110, 126, 158),
        anchor="rm",
    )

    buffer = io.BytesIO()
    image.save(buffer, "PNG", optimize=True)
    buffer.seek(0)
    return buffer


def build_advent_embed(day: int | None, prize: dict | None, opened: int, total: int = 31):
    """Эмбед ответа на /advent. Чистая сборка — удобно тестировать."""
    embed = discord.Embed(color=COLOR)
    if day is None or prize is None:
        embed.title = "🎄 Адвент-календарь"
        embed.description = "Все доступные окна уже открыты — приходи завтра 🎁"
    elif prize["kind"] == "role":
        embed.title = f"🎄 Окно {day} открыто"
        embed.description = f"Приз: **{prize['name']}** — роль уже на тебе 🎉"
    else:
        embed.title = f"🎄 Окно {day} открыто"
        label = TREATS[prize["treat"]]["label"]
        embed.description = (
            f"Приз: {prize['text']}\n\n"
            f"Теперь это можно подарить: `/угостить @ник` → «{label}»"
        )
    embed.add_field(name="Открыто", value=f"{opened} / {total}", inline=True)
    embed.set_footer(text=f"сборка {BUILD} · одно окно в день")
    return embed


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

            prize = None
            if day is not None:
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
                done.add(day)
                claims["users"][uid] = sorted(done)
                save(NEWYEAR_FILE, data)

            embed = build_advent_embed(day, prize, len(done))
            try:
                image = make_calendar_image(
                    today, done, interaction.guild.name, now.year
                )
            except Exception:  # noqa: BLE001
                log.exception("Не смог собрать картинку адвента")
                image = None
            if image is None:
                await interaction.response.send_message(embed=embed, ephemeral=True)
                return
            embed.set_image(url="attachment://advent.png")
            await interaction.response.send_message(
                embed=embed,
                file=discord.File(image, filename="advent.png"),
                ephemeral=True,
            )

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
