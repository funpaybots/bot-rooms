# -*- coding: utf-8 -*-
"""Квест «Кто украл подарки»: улики, заседание, обвинение и итоги.

Расписание (МСК, декабрь):
  13–17 — по одной улике в 19:00;
  18 в 18:00 — заседание, по реплике подозреваемого в минуту;
  18 в 19:00 — открывается обвинение (кнопки и /обвинить);
  18 в 21:00 — итоги, роль детективам и диплом в ЛС.

Всё выключается через /setup_quest enabled:False.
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
from version import BUILD

log = logging.getLogger(__name__)

QUEST_FILE = "quest.json"

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FONT_BOLD = os.path.join(BASE_DIR, "assets", "fonts", "PT_Serif-Bold.ttf")
FONT_REGULAR = os.path.join(BASE_DIR, "assets", "fonts", "PT_Serif-Regular.ttf")

MSK = datetime.timezone(datetime.timedelta(hours=3))

COLOR = 0x6C5CE7
GOLD = 0xD4AF37
SNOW = 0xE8F1FF

QUEST_YEAR = 2026

EVIDENCE_DAYS = (13, 14, 15, 16, 17)
EVIDENCE_HOUR = 19
HEARING_DAY = 18
HEARING_HOUR = 18
VOTE_HOUR = 19
RESULTS_HOUR = 21

DETECTIVE_ROLE = ("🕵️ Детектив", COLOR)

SUSPECTS = (
    ("santa", "Дед Мороз", "🎅"),
    ("snowmaiden", "Снегурочка", "❄️"),
    ("gnome", "Гном-кладовщик", "🔑"),
    ("snowman", "Снеговик-сторож", "☃️"),
    ("deer", "Олень", "🦌"),
    ("elf", "Эльф-стажёр", "🧝"),
)

SUSPECT_BY_KEY = {key: (name, emoji) for key, name, emoji in SUSPECTS}

CULPRIT = "elf"

EVIDENCE = (
    "Следы у кладовой маленькие и частые — кто-то шёл на цыпочках. Сапоги "
    "Деда Мороза и копыта Оленя сюда явно не подходят.",
    "На полке остался обрывок зелёной ткани с блёстками. У Снегурочки шуба "
    "синяя, у Гнома — коричневая. Зелёный костюм только у Эльфа.",
    "Ключ от кладовой пропадал днём, а к вечеру вернулся сам. Гном клянётся, "
    "что нашёл его в кармане. Кто-то подбросил — но зачем?",
    "Снеговик видел, как кто-то маленький выносил мешок через заднюю дверь. "
    "Он решил, что это помощник Деда Мороза, и тревогу поднимать не стал.",
    "В приюте нашли подарки. Дети говорят: приходил «маленький помощник» и "
    "сказал, что это от всех. В списках приюта не было двоих — их забыли.",
)

HEARING_LINES = {
    "santa": "Мне ли воровать подарки? Я их сам раздаю. И вообще, весь вечер "
             "я был на площади — спросите любого.",
    "snowmaiden": "Я раздавала снежинки у ёлки. Полсервера меня видело, "
                  "у меня железное алиби.",
    "gnome": "Ключ я потерял днём. Кто взял — не знаю. Вернул сам, в карман. "
             "Я даже не заметил когда.",
    "snowman": "Я стоял на посту. Ночь была тихая. Только морковка пропала. "
               "И следы... маленькие. Я думал, показалось.",
    "deer": "Я вёз сани. Куда — не ваше дело. Меня попросили. Больше ничего "
            "не скажу.",
    "elf": "Я всю ночь чинил гирлянду. Ключ мне подбросили, честно! И вообще, "
           "я маленький, мне тяжело.",
}

CONFESSION = (
    "Да, это я. В списках не было двоих детей из приюта — их просто забыли. "
    "Я взял ключ, пока Гном отвернулся, и унёс мешок. Подарки уже у них. "
    "Если это воровство — я готов вернуть. Только не забирайте у детей."
)

VERDICT_GOOD = (
    "Дело раскрыто: подарки унесли не ради наживы, а чтобы никто не остался "
    "без праздника. Эльф-стажёр признался и вернул ключ. Дед Мороз лично "
    "дописал двоих детей в список."
)


def _now() -> datetime.datetime:
    return datetime.datetime.now(MSK)


def _dt(day: int, hour: int) -> datetime.datetime:
    return datetime.datetime(QUEST_YEAR, 12, day, hour, 0, tzinfo=MSK)


def phase(now: datetime.datetime | None = None) -> str:
    """Стадия квеста: before / evidence / hearing / vote / results."""
    now = now or _now()
    if now < _dt(EVIDENCE_DAYS[0], EVIDENCE_HOUR):
        return "before"
    if now < _dt(HEARING_DAY, HEARING_HOUR):
        return "evidence"
    if now < _dt(HEARING_DAY, VOTE_HOUR):
        return "hearing"
    if now < _dt(HEARING_DAY, RESULTS_HOUR):
        return "vote"
    return "results"


def opened_evidence(now: datetime.datetime | None = None) -> list:
    """Дни, чьи улики уже опубликованы по времени."""
    now = now or _now()
    return [day for day in EVIDENCE_DAYS if now >= _dt(day, EVIDENCE_HOUR)]


def voting_open(now: datetime.datetime | None = None) -> bool:
    now = now or _now()
    return _dt(HEARING_DAY, VOTE_HOUR) <= now < _dt(HEARING_DAY, RESULTS_HOUR)


def _fmt_date(day: datetime.date) -> str:
    return day.strftime("%d.%m")


def _fmt_dt(day: int, hour: int) -> str:
    return f"{day:02d}.12 в {hour:02d}:00"


def _all() -> dict:
    data = load(QUEST_FILE, {})
    if not isinstance(data, dict):
        data = {}
    data.setdefault("guilds", {})
    return data


def _gcfg(data: dict, guild_id: int) -> dict:
    cfg = data["guilds"].setdefault(str(guild_id), {})
    cfg.setdefault("posted", {})
    cfg["posted"].setdefault("evidence", [])
    cfg.setdefault("accused", {})
    return cfg


def accuse(cfg: dict, user_id: int, key: str, now: datetime.datetime | None = None) -> tuple:
    """Записать обвинение. Возвращает (ок, текст для человека)."""
    if key not in SUSPECT_BY_KEY:
        return False, "Такого подозреваемого нет."
    if not voting_open(now):
        return False, "Обвинение сейчас закрыто."
    uid = str(user_id)
    if uid in cfg.setdefault("accused", {}):
        prev = SUSPECT_BY_KEY.get(cfg["accused"][uid], ("кто-то", ""))[0]
        return False, f"Ты уже обвинял: {prev}. Изменить нельзя."
    cfg["accused"][uid] = key
    return True, f"Обвинение принято: {SUSPECT_BY_KEY[key][0]}. Осталось дождаться итогов."


def winners(cfg: dict) -> list:
    return [uid for uid, key in (cfg.get("accused") or {}).items() if key == CULPRIT]


def build_evidence_embed(day: int) -> discord.Embed:
    index = EVIDENCE_DAYS.index(day) + 1
    embed = discord.Embed(
        title=f"🕵️ Улика {index}/{len(EVIDENCE_DAYS)} · {_fmt_dt(day, EVIDENCE_HOUR)}",
        color=COLOR,
        description=EVIDENCE[index - 1],
    )
    embed.set_footer(text=f"Дело о пропавших подарках · сборка {BUILD}")
    return embed


def build_hearing_embed(key: str) -> discord.Embed:
    name, emoji = SUSPECT_BY_KEY[key]
    embed = discord.Embed(
        title=f"{emoji} {name}",
        color=COLOR,
        description=f"*{HEARING_LINES[key]}*",
    )
    embed.set_footer(text="Заседание · слово подозреваемому")
    return embed


def build_vote_embed() -> discord.Embed:
    lines = [f"{emoji} {name}" for _, name, emoji in SUSPECTS]
    embed = discord.Embed(
        title="🕵️ Пора обвинять",
        color=COLOR,
        description=(
            "Шесть подозреваемых, одно обвинение. Нажми кнопку или напиши "
            "`/обвинить` — ответ принимается один раз и не меняется.\n\n"
            + " · ".join(lines)
        ),
    )
    embed.add_field(
        name="До итогов",
        value=f"{_fmt_dt(HEARING_DAY, RESULTS_HOUR)}",
        inline=True,
    )
    embed.set_footer(text=f"сборка {BUILD}")
    return embed


def build_case_embed(now: datetime.datetime | None = None) -> discord.Embed:
    """Досье: что уже известно и что ещё закрыто."""
    now = now or _now()
    stage = phase(now)
    opened = opened_evidence(now)

    if stage == "before":
        embed = discord.Embed(
            title="🕵️ Дело о пропавших подарках",
            color=COLOR,
            description=(
                "Дело ещё не открыто. Первая улика — "
                f"{_fmt_dt(EVIDENCE_DAYS[0], EVIDENCE_HOUR)}."
            ),
        )
        embed.set_footer(text=f"сборка {BUILD}")
        return embed

    lines = []
    for index, day in enumerate(EVIDENCE_DAYS, start=1):
        if day in opened:
            lines.append(f"**Улика {index}.** {EVIDENCE[index - 1]}")
        else:
            lines.append(f"**Улика {index}.** *Откроется {_fmt_dt(day, EVIDENCE_HOUR)}*")

    embed = discord.Embed(
        title=f"🕵️ Дело о пропавших подарках · {len(opened)}/{len(EVIDENCE_DAYS)}",
        color=COLOR,
        description="\n\n".join(lines),
    )
    embed.add_field(
        name="Подозреваемые",
        value=" · ".join(f"{emoji} {name}" for _, name, emoji in SUSPECTS),
        inline=False,
    )
    if stage == "vote":
        status = "Обвинение открыто — `/обвинить`"
    elif stage == "results":
        status = "Дело закрыто"
    elif stage == "hearing":
        status = "Идёт заседание"
    else:
        status = "Собираем улики"
    embed.add_field(name="Статус", value=status, inline=True)
    embed.set_footer(text=f"сборка {BUILD}")
    return embed


def build_verdict_embed(accused_names: dict, winner_ids: list) -> discord.Embed:
    """Итоги: разгадка, признание и список тех, кто угадал."""
    name, emoji = SUSPECT_BY_KEY[CULPRIT]
    embed = discord.Embed(
        title=f"⚖️ Дело закрыто · виновен: {emoji} {name}",
        color=GOLD,
        description=f"*{CONFESSION}*\n\n{VERDICT_GOOD}",
    )
    if winner_ids:
        lines = [accused_names.get(uid, "кто-то") for uid in winner_ids]
        embed.add_field(
            name=f"Раскрыли дело ({len(lines)})",
            value="\n".join(f"🕵️ {line}" for line in lines),
            inline=False,
        )
    else:
        embed.add_field(
            name="Раскрыли дело",
            value="Никто не угадал. В следующем году повезёт.",
            inline=False,
        )
    embed.set_footer(text=f"сборка {BUILD}")
    return embed


def _safe_name(name: str, limit: int = 24) -> str:
    """Убираем эмодзи и служебные символы — шрифт их не нарисует."""
    cleaned = re.sub(r"[^\w\s\-.,'()]", "", name or "", flags=re.UNICODE).strip()
    return (cleaned or "Детектив")[:limit]


def _snowflake(d, x, y, r, color):
    for angle in range(0, 360, 60):
        rad = math.radians(angle)
        d.line(
            [(x, y), (x + math.cos(rad) * r, y + math.sin(rad) * r)],
            fill=color,
            width=1,
        )


def _text_at(d, x, y, text, font, fill, anchor="mm"):
    d.text((x, y), text, font=font, fill=fill, anchor=anchor)


def make_diploma(name: str, date_text: str = "18 декабря 2026") -> io.BytesIO:
    """Диплом детектива в PNG. Чистая функция — удобно тестировать."""
    from PIL import Image, ImageDraw, ImageFont

    width, height = 900, 620
    image = Image.new("RGB", (width, height), (10, 16, 34))
    draw = ImageDraw.Draw(image)

    for y in range(height):
        t = y / height
        draw.line(
            [(0, y), (width, y)],
            fill=(int(10 + 12 * t), int(16 + 20 * t), int(34 + 38 * t)),
        )

    draw.rectangle([18, 18, width - 18, height - 18], outline=(212, 175, 55), width=3)
    draw.rectangle([30, 30, width - 30, height - 30], outline=(212, 175, 55), width=1)

    rnd = random.Random(42)
    for _ in range(46):
        x = rnd.uniform(40, width - 40)
        y = rnd.uniform(40, height - 40)
        r = rnd.uniform(2.0, 5.5)
        _snowflake(draw, x, y, r, (58, 74, 110))

    title_font = ImageFont.truetype(FONT_BOLD, 46)
    small_font = ImageFont.truetype(FONT_REGULAR, 20)
    name_font = ImageFont.truetype(FONT_BOLD, 44)
    body_font = ImageFont.truetype(FONT_REGULAR, 23)
    sign_font = ImageFont.truetype(FONT_REGULAR, 22)
    seal_font = ImageFont.truetype(FONT_BOLD, 17)

    _text_at(draw, width / 2, 96, "ДИПЛОМ ДЕТЕКТИВА", title_font, (212, 175, 55))
    _text_at(draw, width / 2, 142, "квест «Кто украл подарки»", small_font, (170, 185, 210))

    _text_at(draw, width / 2, 232, _safe_name(name), name_font, (240, 244, 252))
    draw.line([(210, 272), (width - 210, 272)], fill=(90, 105, 145), width=1)

    _text_at(
        draw,
        width / 2,
        318,
        "раскрыл(а) дело о пропавших подарках",
        body_font,
        (214, 224, 240),
    )
    _text_at(
        draw,
        width / 2,
        356,
        "и вернул праздник тем, кого забыли",
        body_font,
        (214, 224, 240),
    )

    _text_at(draw, width / 2, 470, date_text, small_font, (170, 185, 210))

    draw.line([(96, 524), (330, 524)], fill=(90, 105, 145), width=1)
    _text_at(draw, 96, 548, "— Дед Мороз", sign_font, (200, 212, 232), anchor="lm")

    cx, cy, radius = width - 150, height - 130, 62
    draw.ellipse([cx - radius, cy - radius, cx + radius, cy + radius], outline=(212, 175, 55), width=3)
    draw.ellipse(
        [cx - radius + 7, cy - radius + 7, cx + radius - 7, cy + radius - 7],
        outline=(212, 175, 55),
        width=1,
    )
    _text_at(draw, cx, cy - 12, "ДЕЛО", seal_font, (212, 175, 55))
    _text_at(draw, cx, cy + 12, "ЗАКРЫТО", seal_font, (212, 175, 55))

    buffer = io.BytesIO()
    image.save(buffer, "PNG", optimize=True)
    buffer.seek(0)
    return buffer


class AccuseButton(discord.ui.Button):
    def __init__(self, cog: "Quest", guild_id: int, key: str, name: str, emoji: str, row: int):
        super().__init__(
            label=name,
            emoji=emoji,
            style=discord.ButtonStyle.secondary,
            custom_id=f"quest_accuse:{guild_id}:{key}",
            row=row,
        )
        self.cog = cog
        self.guild_id = guild_id
        self.key = key

    async def callback(self, interaction: discord.Interaction):
        if interaction.guild_id != self.guild_id:
            await interaction.response.send_message(
                "Эта кнопка от другого сервера.", ephemeral=True
            )
            return
        await self.cog.handle_accuse(interaction, self.key)


class AccuseView(discord.ui.View):
    def __init__(self, cog: "Quest", guild_id: int):
        super().__init__(timeout=None)
        for index, (key, name, emoji) in enumerate(SUSPECTS):
            self.add_item(
                AccuseButton(cog, guild_id, key, name, emoji, row=0 if index < 3 else 1)
            )


class Quest(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self._lock = asyncio.Lock()

    async def cog_load(self):
        # Кнопки живут после перезапуска: возвращаем view для открытых голосований.
        data = _all()
        for gid, cfg in (data.get("guilds") or {}).items():
            posted = cfg.get("posted") or {}
            if posted.get("vote") and not posted.get("results"):
                try:
                    self.bot.add_view(AccuseView(self, int(gid)))
                except Exception:  # noqa: BLE001
                    log.exception("Не смог восстановить кнопки квеста для %s", gid)

    async def cog_unload(self):
        self._tick.cancel()

    @commands.Cog.listener()
    async def on_ready(self):
        if not self._tick.is_running():
            self._tick.start()

    # ── Команды ──────────────────────────────────────────────────────────────

    @app_commands.command(name="дело", description="Досье квеста: улики и подозреваемые 🕵️")
    @app_commands.guild_only()
    @app_commands.checks.cooldown(1, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def case(self, interaction: discord.Interaction):
        await interaction.response.send_message(embed=build_case_embed(), ephemeral=True)

    @app_commands.command(name="обвинить", description="Назвать того, кто украл подарки ⚖️")
    @app_commands.guild_only()
    @app_commands.describe(suspect="Кого обвиняешь")
    @app_commands.choices(
        suspect=[
            app_commands.Choice(name=f"{emoji} {name}", value=key)
            for key, name, emoji in SUSPECTS
        ]
    )
    @app_commands.checks.cooldown(1, 5.0, key=lambda i: (i.guild_id, i.user.id))
    async def accuse_cmd(self, interaction: discord.Interaction, suspect: app_commands.Choice[str]):
        await self.handle_accuse(interaction, suspect.value)

    async def handle_accuse(self, interaction: discord.Interaction, key: str):
        if interaction.guild_id is None:
            await interaction.response.send_message("Обвинять можно только на сервере.", ephemeral=True)
            return
        async with self._lock:
            data = _all()
            cfg = _gcfg(data, interaction.guild_id)
            ok, message = accuse(cfg, interaction.user.id, key)
            if ok:
                save(QUEST_FILE, data)
        await interaction.response.send_message(message, ephemeral=True)

    # ── Настройка ────────────────────────────────────────────────────────────

    @app_commands.command(name="setup_quest", description="Настроить квест «Кто украл подарки» 🕵️")
    @app_commands.guild_only()
    @app_commands.describe(
        channel="Канал для улик, заседания и итогов",
        enabled="Включить или выключить квест",
    )
    @app_commands.checks.has_permissions(administrator=True)
    async def setup_quest(
        self,
        interaction: discord.Interaction,
        channel: discord.TextChannel = None,
        enabled: bool = None,
    ):
        data = _all()
        cfg = _gcfg(data, interaction.guild.id)
        if channel is not None:
            cfg["channel_id"] = channel.id
            if enabled is None:
                enabled = True
        if enabled is not None:
            cfg["enabled"] = bool(enabled)
        save(QUEST_FILE, data)

        ch = interaction.guild.get_channel(int(cfg.get("channel_id") or 0))
        state = "включён" if cfg.get("enabled") else "выключен"
        embed = discord.Embed(
            title="🕵️ Квест «Кто украл подарки»",
            color=COLOR,
            description=(
                f"Статус: **{state}**\n"
                f"Канал: {ch.mention if ch else '—'}\n\n"
                f"Улики: {_fmt_dt(EVIDENCE_DAYS[0], EVIDENCE_HOUR)} — "
                f"{_fmt_dt(EVIDENCE_DAYS[-1], EVIDENCE_HOUR)}\n"
                f"Заседание: {_fmt_dt(HEARING_DAY, HEARING_HOUR)}\n"
                f"Обвинение: {_fmt_dt(HEARING_DAY, VOTE_HOUR)} — "
                f"{_fmt_dt(HEARING_DAY, RESULTS_HOUR)}\n"
                f"Итоги: {_fmt_dt(HEARING_DAY, RESULTS_HOUR)}"
            ),
        )
        embed.set_footer(text=f"Досье: /дело · сборка {BUILD}")
        await interaction.response.send_message(embed=embed, ephemeral=True)

    # ── Ошибки ───────────────────────────────────────────────────────────────

    async def cog_app_command_error(self, interaction: discord.Interaction, error):
        if isinstance(error, app_commands.CommandOnCooldown):
            msg = f"Рано 🙂 Подожди {error.retry_after:.0f} с."
        elif isinstance(error, app_commands.MissingPermissions):
            msg = "Нужны права администратора."
        else:
            log.error("Ошибка команды квеста", exc_info=error)
            msg = "Что-то пошло не так — попробуй ещё раз."
        if interaction.response.is_done():
            await interaction.followup.send(msg, ephemeral=True)
        else:
            await interaction.response.send_message(msg, ephemeral=True)

    # ── Фоновые задачи ───────────────────────────────────────────────────────

    @tasks.loop(seconds=60)
    async def _tick(self):
        try:
            now = _now()
            for guild in list(self.bot.guilds):
                data = _all()
                cfg = _gcfg(data, guild.id)
                if not cfg.get("enabled") or not cfg.get("channel_id"):
                    continue
                channel = guild.get_channel(int(cfg["channel_id"]))
                if channel is None:
                    continue
                await self._publish_evidence(data, guild, cfg, channel, now)
                await self._publish_hearing(data, guild, cfg, channel, now)
                await self._open_vote(data, guild, cfg, channel, now)
                await self._publish_results(data, guild, cfg, channel, now)
        except Exception:
            log.exception("Тик квеста упал")

    @_tick.before_loop
    async def _before_tick(self):
        await self.bot.wait_until_ready()

    async def _publish_evidence(self, data, guild, cfg, channel, now):
        posted = cfg["posted"].setdefault("evidence", [])
        opened = [day for day in EVIDENCE_DAYS if now >= _dt(day, EVIDENCE_HOUR)]
        late = len(opened) - len(posted) > 1
        for day in opened:
            if day in posted:
                continue
            embed = build_evidence_embed(day)
            if late:
                embed.set_footer(text=f"Запоздалая запись · сборка {BUILD}")
            try:
                await channel.send(embed=embed)
            except discord.HTTPException:
                log.exception("Не смог опубликовать улику %s", day)
                continue
            posted.append(day)
            save(QUEST_FILE, data)

    async def _publish_hearing(self, data, guild, cfg, channel, now):
        if not (_dt(HEARING_DAY, HEARING_HOUR) <= now < _dt(HEARING_DAY, VOTE_HOUR)):
            return
        sent = int(cfg["posted"].get("hearing") or 0)
        if sent >= len(SUSPECTS):
            return
        key = SUSPECTS[sent][0]
        try:
            await channel.send(embed=build_hearing_embed(key))
        except discord.HTTPException:
            log.exception("Не смог опубликовать реплику %s", key)
            return
        cfg["posted"]["hearing"] = sent + 1
        save(QUEST_FILE, data)

    async def _open_vote(self, data, guild, cfg, channel, now):
        if not voting_open(now) or cfg["posted"].get("vote"):
            return
        view = AccuseView(self, guild.id)
        try:
            await channel.send(embed=build_vote_embed(), view=view)
        except discord.HTTPException:
            log.exception("Не смог открыть обвинение")
            return
        cfg["posted"]["vote"] = True
        save(QUEST_FILE, data)

    async def _publish_results(self, data, guild, cfg, channel, now):
        if now < _dt(HEARING_DAY, RESULTS_HOUR) or cfg["posted"].get("results"):
            return
        cfg["posted"]["results"] = True
        save(QUEST_FILE, data)

        accused = cfg.get("accused") or {}
        win_ids = winners(cfg)

        role = await self._ensure_role(guild)
        names = {}
        for uid in win_ids:
            member = guild.get_member(int(uid))
            if member is None:
                continue
            names[uid] = member.display_name
            if role is not None:
                try:
                    await member.add_roles(role, reason="Раскрыл дело о подарках")
                except discord.HTTPException:
                    log.exception("Не смог выдать роль детектива %s", member.id)
            try:
                await member.send(
                    embed=discord.Embed(
                        title="🕵️ Дело раскрыто",
                        color=GOLD,
                        description=(
                            "Ты угадал вора и получаешь диплом детектива. "
                            "Спасибо, что не дал празднику пропасть."
                        ),
                    ),
                    file=discord.File(make_diploma(member.display_name), filename="diploma.png"),
                )
            except discord.HTTPException:
                # ЛС закрыты — отдаём диплом в канал, чтобы не потерялся.
                try:
                    await channel.send(
                        content=f"{member.mention}, твоя ЛС закрыта — держи диплом здесь.",
                        file=discord.File(make_diploma(member.display_name), filename="diploma.png"),
                    )
                except discord.HTTPException:
                    log.exception("Не смог доставить диплом %s", member.id)

        embed = build_verdict_embed(names, [uid for uid in win_ids if uid in names])
        try:
            await channel.send(embed=embed)
        except discord.HTTPException:
            log.exception("Не смог опубликовать итоги")

    async def _ensure_role(self, guild):
        name, color = DETECTIVE_ROLE
        role = discord.utils.get(guild.roles, name=name)
        if role is not None:
            return role
        try:
            return await guild.create_role(
                name=name, color=discord.Color(color), reason="Квест: дело о подарках"
            )
        except discord.HTTPException:
            log.exception("Не смог создать роль детектива")
            return None


async def setup(bot: commands.Bot):
    await bot.add_cog(Quest(bot))
