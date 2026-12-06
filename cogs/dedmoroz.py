# -*- coding: utf-8 -*-
"""Дело «Дед Мороз пропал» — асинхронный детектив Night Cat.

Сюжет и ответ лежат в зашифрованном assets/dedmoroz_story.dat (ключ — в env
DEDMOROZ_KEY). В коде только механика: гейты по уликам, досье, допросы,
алиби, обвинение, очки и финал. Публичный git не знает, кто виноват.

Расписание и тексты берутся из сюжета. Всё выключается через
/setup_dedmoroz enabled:False; старый квест остаётся архивом.
"""

from __future__ import annotations

import asyncio
import datetime
import logging

import discord
from discord import app_commands
from discord.ext import commands, tasks

import dedmoroz_core as core
from storage import load, save
from version import BUILD

log = logging.getLogger(__name__)

DATA_FILE = "dedmoroz.json"

COLOR = 0x6C5CE7
GOLD = 0xD4AF37
SNOW = 0xE8F1FF
RED = 0x9B2C2C

try:
    STORY = core.load_story()
except core.StoryError as exc:  # сюжет не обязателен для запуска бота
    STORY = None
    log.error("Сюжет «Дед Мороз пропал» не загружен: %s", exc)

MSK = core.MSK

THEME_TITLES = {
    "alibi": "Алиби",
    "secret": "Секрет",
    "detail": "Деталь",
    "contradiction": "Противоречие",
}

DOSSIER_TITLES = {
    "who": "Кто он",
    "motive": "Что скрывает",
    "alibi": "Алиби",
    "quote": "Говорит",
}


# ── Данные ───────────────────────────────────────────────────────────────────


def _all() -> dict:
    data = load(DATA_FILE, {})
    if not isinstance(data, dict):
        data = {}
    data.setdefault("guilds", {})
    return data


def _gcfg(data: dict, guild_id: int) -> dict:
    cfg = data["guilds"].setdefault(str(guild_id), {})
    return core.ensure_cfg(cfg)


def _suspects() -> list:
    return (STORY or {}).get("suspects", [])


def _spectator_name(story: dict, key: str) -> str:
    row = core.suspect_map(story).get(key)
    return f"{row['emoji']} {row['name']}" if row else "—"


# ── Эмбеды ───────────────────────────────────────────────────────────────────


def build_case_embed(moment: datetime.datetime | None = None) -> discord.Embed:
    moment = moment or core.now()
    stage = core.phase(STORY, moment)
    opened = core.opened_evidence(STORY, moment)
    total = len(STORY["evidence"])

    if stage == "before":
        first = core.parse_dt(STORY["evidence"][0]["at"])
        return discord.Embed(
            title=f"🕵️ {STORY['title']}",
            color=COLOR,
            description=f"Дело ещё не открыто. Первая улика — {core.fmt_dt(first)}.",
        ).set_footer(text=f"сборка {BUILD}")

    lines = []
    for item in STORY["evidence"]:
        if item in opened:
            lines.append(f"**{item['index']}.** {item['caption']}")
        else:
            lines.append(f"**{item['index']}.** 🔒 {core.fmt_dt(core.parse_dt(item['at']))}")

    embed = discord.Embed(
        title=f"🕵️ {STORY['title']} · {len(opened)}/{total}",
        color=COLOR,
        description=STORY["intro"]["text"] + "\n\n" + "\n".join(lines),
    )
    embed.add_field(name="Вопрос", value=STORY["intro"]["question"], inline=False)
    embed.add_field(
        name="Десять подозреваемых",
        value=" · ".join(f"{s['emoji']} {s['name']}" for s in _suspects()) or "—",
        inline=False,
    )
    fields = core.dossier_fields(STORY, moment)
    embed.add_field(
        name="Досье",
        value=f"открыто {len(fields)} из 4 блоков",
        inline=True,
    )
    allowed = core.interrogation_allowed(STORY, [], moment)
    embed.add_field(
        name="Допрос",
        value=f"темы: {', '.join(THEME_TITLES[t] for t in allowed)}",
        inline=True,
    )
    if stage == "vote":
        status = "Обвинение открыто — одна попытка"
    elif stage == "results":
        status = "Дело закрыто"
    else:
        nxt = core.next_evidence(STORY, moment)
        status = f"Следующая улика {core.fmt_dt(core.parse_dt(nxt['at']))}" if nxt else "Собираем улики"
    embed.add_field(name="Статус", value=status, inline=False)
    embed.set_footer(text=f"сборка {BUILD} · /досье · /допросить · /алиби")
    return embed


def build_hub_embed(moment: datetime.datetime | None = None) -> discord.Embed:
    moment = moment or core.now()
    stage = core.phase(STORY, moment)
    opened = core.opened_evidence(STORY, moment)
    embed = discord.Embed(
        title=f"🕵️ {STORY['title']}",
        color=COLOR,
        description=(
            "Десять сотрудников, шесть улик и одна запертая дверь.\n\n"
            "Кнопки ниже — то же, что команды. Досье и допрос открываются "
            "по мере улик: раньше времени никто не расскажет лишнего."
        ),
    )
    embed.add_field(name="Улики", value=f"{len(opened)} / {len(STORY['evidence'])}", inline=True)
    if stage == "before":
        status = "Дело ещё не открыто"
    elif stage == "results":
        status = "Дело закрыто"
    elif stage == "vote":
        status = "Обвинение открыто"
    else:
        status = "Собираем улики"
    embed.add_field(name="Статус", value=status, inline=True)
    embed.add_field(
        name="Расписание",
        value=(
            f"Улики: {core.fmt_day(core.parse_dt(STORY['evidence'][0]['at']))} — "
            f"{core.fmt_day(core.parse_dt(STORY['evidence'][-1]['at']))}\n"
            f"Обвинение: с {core.fmt_dt(core.vote_open_at(STORY))}\n"
            f"Финал: {core.fmt_dt(core.results_at(STORY))}"
        ),
        inline=False,
    )
    embed.set_footer(text=f"сборка {BUILD} · кнопки работают всегда")
    return embed


def build_howto_embed() -> discord.Embed:
    embed = discord.Embed(
        title="🕵️ Как играть",
        color=COLOR,
        description=(
            "**1.** Улики выходят по расписанию. Каждая — факт, а не версия.\n"
            "**2.** Досье открывается слоями: кто он → что скрывает → алиби → "
            "что говорит. Новый слой — после очередной улики.\n"
            "**3.** Допрос — по темам. Алиби можно спрашивать сразу, секрет — "
            "после 2-й улики, деталь — после 4-й, противоречие — после 6-й "
            "и только если спрошены все три.\n"
            "**4.** Алиби — мини-игра: отметь ложные утверждения. Проверка "
            "только в финале, без мгновенной подсказки.\n"
            "**5.** Обвинение — один раз, после последней улики. Нужно назвать "
            "и подозреваемого, и причину. Роль «Детектив» — только за оба "
            "верных ответа.\n\n"
            "Команды: `/дело`, `/досье`, `/допросить`, `/алиби`, `/обвинить`, "
            "`/профиль`, `/топ`, `/детектив`."
        ),
    )
    embed.set_footer(text=f"сборка {BUILD}")
    return embed


def build_dossier_embed(key: str, moment: datetime.datetime | None = None) -> discord.Embed:
    moment = moment or core.now()
    row = core.suspect_map(STORY)[key]
    fields = core.dossier_fields(STORY, moment)
    locked = {field: (need, when) for field, need, when in core.dossier_locked(STORY, moment)}
    embed = discord.Embed(
        title=f"📁 Досье · {row['emoji']} {row['name']}",
        color=COLOR,
        description=row["who"] if "who" in fields else "🔒 Досье закрыто.",
    )
    embed.add_field(name="Роль", value=row["role"], inline=True)
    for field in ("motive", "alibi", "quote"):
        if field in fields:
            embed.add_field(name=DOSSIER_TITLES[field], value=row[field], inline=False)
        else:
            need, when = locked.get(field, (0, core.now()))
            embed.add_field(
                name=DOSSIER_TITLES[field],
                value=f"🔒 откроется после улики {need} · {core.fmt_dt(when)}",
                inline=False,
            )
    embed.set_footer(text=f"сборка {BUILD} · допрос: /допросить")
    return embed


def build_interrogation_embed(key: str, theme: str, text: str) -> discord.Embed:
    row = core.suspect_map(STORY)[key]
    embed = discord.Embed(
        title=f"🔎 Допрос · {row['emoji']} {row['name']}",
        description=f"*{text}*",
        color=COLOR,
    )
    embed.add_field(name="Тема", value=THEME_TITLES.get(theme, theme), inline=True)
    embed.set_footer(text=f"сборка {BUILD} · показания — не признание")
    return embed


def build_evidence_embed(item: dict) -> discord.Embed:
    total = len(STORY["evidence"])
    embed = discord.Embed(
        title=f"🕵️ Улика {item['index']}/{total} · {item['title']}",
        color=COLOR,
        description=item["text"],
    )
    reaction = item.get("reaction") or {}
    if reaction.get("key") in core.suspect_map(STORY):
        embed.add_field(
            name="Реакция",
            value=f"**{_spectator_name(STORY, reaction['key'])}:** *{reaction.get('line', '')}*",
            inline=False,
        )
    when = core.fmt_dt(core.parse_dt(item["at"]))
    if item["index"] == total:
        embed.set_footer(text=f"{when} · обвинение открыто · сборка {BUILD}")
    else:
        embed.set_footer(text=f"{when} · сборка {BUILD}")
    return embed


def build_scene_embed(item: dict) -> discord.Embed:
    embed = discord.Embed(title=item["title"], color=SNOW, description=item["text"])
    embed.set_footer(text=f"{core.fmt_day(core.parse_dt(item['at']))} · сборка {BUILD}")
    return embed


def build_question_embed(item: dict) -> discord.Embed:
    options = "\n".join(
        f"**{letter}.** {option}" for letter, option in zip("ABCD", item["options"])
    )
    return discord.Embed(
        title=f"💡 Вопрос дня · {core.fmt_day(core.parse_dt(item['at']))}",
        color=SNOW,
        description=f"**{item['question']}**\n\n{options}\n\nОтвет — один раз. Разбор завтра.",
    ).set_footer(text=f"сборка {BUILD} · +2 за верный, +1 за участие")


def build_recap_embed(item: dict, votes: list) -> discord.Embed:
    """votes — [(выбор, верно)] по всем ответившим."""
    correct = int(item["answer"])
    counts = [0] * len(item["options"])
    for choice, _ok in votes:
        if 0 <= choice < len(counts):
            counts[choice] += 1
    distribution = "\n".join(
        f"{letter}. {option} — {count}"
        for letter, option, count in zip("ABCD", item["options"], counts)
    )
    ok_count = sum(1 for _choice, ok in votes if ok)
    embed = discord.Embed(
        title=f"💡 Разбор · {core.fmt_day(core.parse_dt(item['at']))}",
        color=SNOW,
        description=(
            f"**{item['question']}**\n\n"
            f"Верно: **{ 'ABCD'[correct] }. {item['options'][correct]}**\n"
            f"{item['why']}\n\n{distribution}"
        ),
    )
    embed.add_field(
        name="Ответили",
        value=f"{len(votes)} · верно {ok_count}",
        inline=True,
    )
    embed.set_footer(text=f"сборка {BUILD}")
    return embed


def build_alibi_embed(moment: datetime.datetime | None = None) -> discord.Embed:
    moment = moment or core.now()
    lines = [
        f"**{index}.** {_spectator_name(STORY, row['key'])}: «{row['statement']}»"
        for index, row in enumerate(STORY["alibis"], start=1)
    ]
    embed = discord.Embed(
        title="🧩 Проверка алиби",
        color=COLOR,
        description=(
            "Отметь утверждения, которые считаешь ложными. Проверки не будет: "
            "результат и очки — только в финале.\n\n" + "\n".join(lines)
        ),
    )
    embed.set_footer(text=f"сборка {BUILD} · +1 за каждую верную отметку")
    return embed


def build_accuse_embed() -> discord.Embed:
    names = " · ".join(f"{s['emoji']} {s['name']}" for s in _suspects())
    reasons = "\n".join(f"**{index}.** {row['text']}" for index, row in enumerate(STORY["reasons"], start=1))
    embed = discord.Embed(
        title="⚖️ Пора обвинять",
        color=RED,
        description=(
            "Одна попытка и не меняется. Нужно назвать и подозреваемого, "
            "и причину.\n\n"
            f"**Подозреваемые:** {names}\n\n**Причины:**\n{reasons}"
        ),
    )
    embed.add_field(name="До финала", value=core.fmt_dt(core.results_at(STORY)), inline=True)
    embed.set_footer(text=f"сборка {BUILD} · /обвинить")
    return embed


def build_profile_embed(cfg: dict, user: discord.abc.User) -> discord.Embed:
    row = core.progress(cfg, user.id)
    interrogations = row.get("interrogation") or {}
    embed = discord.Embed(
        title=f"🎩 Профиль детектива · {user.display_name}",
        color=COLOR,
    )
    embed.add_field(name="Очки", value=str(row.get("points") or 0), inline=True)
    embed.add_field(name="Досье", value=f"{len(row.get('dossier') or [])} / {len(_suspects())}", inline=True)
    embed.add_field(
        name="Допросы",
        value=f"{len(interrogations)} / {len(_suspects())}",
        inline=True,
    )
    embed.add_field(name="Вопросы дня", value=str(len(row.get("daily") or {})), inline=True)
    embed.add_field(
        name="Алиби",
        value="сдано" if str(user.id) in (cfg.get("alibi") or {}) else "не сдано",
        inline=True,
    )
    accused = (cfg.get("accused") or {}).get(str(user.id))
    embed.add_field(
        name="Обвинение",
        value="принято" if accused else "нет",
        inline=True,
    )
    embed.set_footer(text=f"сборка {BUILD} · /топ")
    return embed


def build_top_embed(cfg: dict, guild: discord.Guild | None) -> discord.Embed:
    rows = core.top(cfg, 10)
    embed = discord.Embed(title="🏆 Топ детективов", color=GOLD)
    if not rows:
        embed.description = "Пока никто не набрал очков. Начни с `/дело`."
        return embed
    lines = []
    for index, (uid, points) in enumerate(rows, start=1):
        member = guild.get_member(int(uid)) if guild else None
        name = member.display_name if member else f"детектив {uid}"
        lines.append(f"**{index}.** {name} — {points}")
    embed.description = "\n".join(lines)
    embed.set_footer(text=f"сборка {BUILD} · очки за досье, допросы, алиби и вопросы")
    return embed


# ── Кнопки и меню ────────────────────────────────────────────────────────────


class AccuseButton(discord.ui.Button):
    def __init__(self, view: "AccuseView"):
        super().__init__(
            label="Обвинить",
            emoji="⚖️",
            style=discord.ButtonStyle.danger,
            custom_id="dm_accuse:submit",
            row=2,
        )
        self.view_ref = view

    async def callback(self, interaction: discord.Interaction):
        await self.view_ref.submit(interaction)


class AccuseView(discord.ui.View):
    def __init__(self, cog: "DedMoroz"):
        super().__init__(timeout=None)
        self.cog = cog
        suspects = [
            discord.SelectOption(
                label=f"{s['name']}",
                value=s["key"],
                emoji=s["emoji"],
                description=s["role"][:90],
            )
            for s in _suspects()
        ]
        self.suspect_select = discord.ui.Select(
            placeholder="Кого обвиняешь?",
            options=suspects,
            min_values=1,
            max_values=1,
            custom_id="dm_accuse:suspect",
            row=0,
        )
        self.reason_select = discord.ui.Select(
            placeholder="Почему?",
            options=[
                discord.SelectOption(label=r["text"][:95], value=r["key"])
                for r in STORY["reasons"]
            ],
            min_values=1,
            max_values=1,
            custom_id="dm_accuse:reason",
            row=1,
        )
        self.add_item(self.suspect_select)
        self.add_item(self.reason_select)
        self.add_item(AccuseButton(self))

    async def submit(self, interaction: discord.Interaction):
        suspect = (self.suspect_select.values or [None])[0]
        reason = (self.reason_select.values or [None])[0]
        if not suspect or not reason:
            await interaction.response.send_message(
                "Выбери подозреваемого и причину.", ephemeral=True
            )
            return
        await self.cog.handle_accuse(interaction, suspect, reason)


class HubButton(discord.ui.Button):
    def __init__(self, cog: "DedMoroz", action: str, label: str, emoji: str, style):
        super().__init__(
            label=label,
            emoji=emoji,
            style=style,
            custom_id=f"dm_hub:{action}",
        )
        self.cog = cog
        self.action = action

    async def callback(self, interaction: discord.Interaction):
        if interaction.guild_id is None:
            await interaction.response.send_message("Кнопки работают только на сервере.", ephemeral=True)
            return
        if self.action == "case":
            await interaction.response.send_message(embed=build_case_embed(), ephemeral=True)
        elif self.action == "howto":
            await interaction.response.send_message(embed=build_howto_embed(), ephemeral=True)
        elif self.action == "board":
            await interaction.response.send_message(embed=build_board_embed(), ephemeral=True)
        elif self.action == "alibi":
            await interaction.response.send_message(
                embed=build_alibi_embed(),
                view=AlibiView(self.cog),
                ephemeral=True,
            )
        elif self.action == "accuse":
            await self.cog.open_accuse(interaction)


class HubSelect(discord.ui.Select):
    def __init__(self, cog: "DedMoroz", kind: str):
        self.cog = cog
        self.kind = kind
        super().__init__(
            placeholder="Открыть досье…" if kind == "dossier" else "Допросить…",
            options=[
                discord.SelectOption(
                    label=s["name"],
                    value=s["key"],
                    emoji=s["emoji"],
                    description=s["role"][:90],
                )
                for s in _suspects()
            ],
            min_values=1,
            max_values=1,
            custom_id=f"dm_hub:{kind}",
            row=1 if kind == "dossier" else 2,
        )

    async def callback(self, interaction: discord.Interaction):
        if interaction.guild_id is None:
            await interaction.response.send_message("Выбор работает только на сервере.", ephemeral=True)
            return
        key = self.values[0]
        if core.phase(STORY) == "before":
            await interaction.response.send_message("Дело ещё не открыто.", ephemeral=True)
            return
        if self.kind == "dossier":
            await self.cog.open_dossier(interaction, key)
            return
        await self.cog.open_interrogation(interaction, key)


class HubView(discord.ui.View):
    def __init__(self, cog: "DedMoroz"):
        super().__init__(timeout=None)
        self.add_item(HubButton(cog, "case", "Дело", "🗂️", discord.ButtonStyle.primary))
        self.add_item(HubButton(cog, "board", "Доска", "🧵", discord.ButtonStyle.secondary))
        self.add_item(HubButton(cog, "accuse", "Обвинить", "⚖️", discord.ButtonStyle.danger))
        self.add_item(HubButton(cog, "alibi", "Алиби", "🧩", discord.ButtonStyle.secondary))
        self.add_item(HubButton(cog, "howto", "Как играть", "❓", discord.ButtonStyle.secondary))
        self.add_item(HubSelect(cog, "dossier"))
        self.add_item(HubSelect(cog, "interrogate"))


class ThemeButton(discord.ui.Button):
    def __init__(self, view: "ThemeView", theme: str):
        super().__init__(
            label=THEME_TITLES[theme],
            style=discord.ButtonStyle.primary if theme != "contradiction" else discord.ButtonStyle.danger,
        )
        self.view_ref = view
        self.theme = theme

    async def callback(self, interaction: discord.Interaction):
        await self.view_ref.cog.deliver_interrogation(
            interaction, self.view_ref.suspect_key, self.theme
        )


class ThemeView(discord.ui.View):
    def __init__(self, cog: "DedMoroz", suspect_key: str, themes: list):
        super().__init__(timeout=300)
        self.cog = cog
        self.suspect_key = suspect_key
        for theme in themes:
            self.add_item(ThemeButton(self, theme))


class AlibiToggle(discord.ui.Button):
    def __init__(self, view: "AlibiView", index: int):
        super().__init__(
            label=str(index),
            style=discord.ButtonStyle.secondary,
            row=(index - 1) // 5,
        )
        self.view_ref = view
        self.index = index

    async def callback(self, interaction: discord.Interaction):
        self.view_ref.toggle(self.index)
        await interaction.response.edit_message(view=self.view_ref)


class AlibiSubmit(discord.ui.Button):
    def __init__(self, view: "AlibiView"):
        super().__init__(
            label="Сдать",
            emoji="🧩",
            style=discord.ButtonStyle.success,
            row=2,
        )
        self.view_ref = view

    async def callback(self, interaction: discord.Interaction):
        await self.view_ref.cog.submit_alibi(interaction, self.view_ref.marked_keys())


class AlibiView(discord.ui.View):
    def __init__(self, cog: "DedMoroz"):
        super().__init__(timeout=600)
        self.cog = cog
        self.marked = set()
        for index in range(1, len(STORY["alibis"]) + 1):
            self.add_item(AlibiToggle(self, index))
        self.add_item(AlibiSubmit(self))

    def toggle(self, index: int):
        if index in self.marked:
            self.marked.discard(index)
        else:
            self.marked.add(index)
        for child in self.children:
            if isinstance(child, AlibiToggle) and child.index == index:
                child.style = (
                    discord.ButtonStyle.danger
                    if index in self.marked
                    else discord.ButtonStyle.secondary
                )

    def marked_keys(self) -> list:
        return [STORY["alibis"][index - 1]["key"] for index in sorted(self.marked)]


class DailyButton(discord.ui.Button):
    def __init__(self, cog: "DedMoroz", day: int, index: int, option: str):
        super().__init__(
            label=f"{'ABCD'[index]}. {option}",
            style=discord.ButtonStyle.secondary,
            custom_id=f"dm_daily:{day}:{index}",
        )
        self.cog = cog
        self.day = day
        self.index = index

    async def callback(self, interaction: discord.Interaction):
        await self.cog.answer_daily(interaction, self.day, self.index)


class DailyView(discord.ui.View):
    def __init__(self, cog: "DedMoroz", day: int, item: dict):
        super().__init__(timeout=None)
        for index, option in enumerate(item["options"]):
            self.add_item(DailyButton(cog, day, index, option))


def build_board_embed(moment: datetime.datetime | None = None) -> discord.Embed:
    moment = moment or core.now()
    opened = core.opened_evidence(STORY, moment)
    embed = discord.Embed(
        title=f"🧵 Доска детектива · {len(opened)}/{len(STORY['evidence'])}",
        color=COLOR,
        description="Схема офиса: " + " · ".join(STORY["board_rooms"]),
    )
    if not opened:
        embed.add_field(name="Хронология", value="Пока пусто.", inline=False)
        return embed
    timeline = []
    for item in opened:
        for entry in item.get("board", []):
            timeline.append(f"`{entry['time']}` · {entry['place']} — {entry['text']}")
    embed.add_field(name="Хронология", value="\n".join(timeline) or "—", inline=False)
    links = sorted({key for item in opened for key in item.get("links", [])})
    embed.add_field(
        name="Нити",
        value=" · ".join(_spectator_name(STORY, key) for key in links) or "—",
        inline=False,
    )
    embed.set_footer(text=f"сборка {BUILD} · доска обновляется с уликами")
    return embed


# ── Автодополнение ───────────────────────────────────────────────────────────


async def suspect_autocomplete(
    interaction: discord.Interaction, current: str
) -> list[app_commands.Choice[str]]:
    if STORY is None:
        return []
    current = (current or "").lower()
    return [
        app_commands.Choice(name=f"{s['emoji']} {s['name']}", value=s["key"])
        for s in _suspects()
        if current in s["name"].lower() or current in s["key"]
    ][:25]


async def theme_autocomplete(
    interaction: discord.Interaction, current: str
) -> list[app_commands.Choice[str]]:
    current = (current or "").lower()
    return [
        app_commands.Choice(name=THEME_TITLES[key], value=key)
        for key in THEME_TITLES
        if current in THEME_TITLES[key].lower() or current in key
    ]


async def reason_autocomplete(
    interaction: discord.Interaction, current: str
) -> list[app_commands.Choice[str]]:
    if STORY is None:
        return []
    current = (current or "").lower()
    return [
        app_commands.Choice(name=r["text"][:100], value=r["key"])
        for r in STORY["reasons"]
        if current in r["text"].lower() or current in r["key"]
    ]


# ── Ког ──────────────────────────────────────────────────────────────────────


class DedMoroz(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self._lock = asyncio.Lock()

    async def cog_load(self):
        if STORY is None:
            raise core.StoryError("сюжет не загружен")
        self.bot.add_view(HubView(self))
        # Обвинение может быть открыто, даже если бот перезапустился.
        if core.voting_open(STORY):
            self.bot.add_view(AccuseView(self))
        # Кнопки вопросов дня живут до разбора.
        for item in STORY["questions"]:
            if core.parse_dt(item["at"]) <= core.now():
                self.bot.add_view(DailyView(self, int(item["day"]), item))

    async def cog_unload(self):
        self._tick.cancel()

    @commands.Cog.listener()
    async def on_ready(self):
        if not self._tick.is_running():
            self._tick.start()

    # ── Команды ──────────────────────────────────────────────────────────────

    @app_commands.command(name="дело", description="Досье дела: улики, подозреваемые и статус 🕵️")
    @app_commands.guild_only()
    @app_commands.checks.cooldown(1, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def case_cmd(self, interaction: discord.Interaction):
        await interaction.response.send_message(embed=build_case_embed(), ephemeral=True)

    @app_commands.command(name="досье", description="Профиль подозреваемого 📁")
    @app_commands.guild_only()
    @app_commands.describe(suspect="Кого открыть")
    @app_commands.autocomplete(suspect=suspect_autocomplete)
    @app_commands.checks.cooldown(1, 5.0, key=lambda i: (i.guild_id, i.user.id))
    async def dossier_cmd(self, interaction: discord.Interaction, suspect: str):
        await self.open_dossier(interaction, suspect)

    @app_commands.command(name="допросить", description="Допросить подозреваемого 🔎")
    @app_commands.guild_only()
    @app_commands.describe(suspect="Кого допрашиваем", theme="О чём спрашиваем")
    @app_commands.autocomplete(suspect=suspect_autocomplete, theme=theme_autocomplete)
    @app_commands.checks.cooldown(1, 5.0, key=lambda i: (i.guild_id, i.user.id))
    async def interrogate_cmd(
        self, interaction: discord.Interaction, suspect: str, theme: str = None
    ):
        if suspect not in core.suspect_map(STORY):
            await interaction.response.send_message("Такого подозреваемого нет.", ephemeral=True)
            return
        if theme is None:
            await self.open_interrogation(interaction, suspect)
            return
        if theme not in THEME_TITLES:
            await interaction.response.send_message("Такой темы нет.", ephemeral=True)
            return
        await self.deliver_interrogation(interaction, suspect, theme)

    @app_commands.command(name="алиби", description="Проверить алиби подозреваемых 🧩")
    @app_commands.guild_only()
    @app_commands.checks.cooldown(1, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def alibi_cmd(self, interaction: discord.Interaction):
        if core.phase(STORY) == "before":
            await interaction.response.send_message("Дело ещё не открыто.", ephemeral=True)
            return
        await interaction.response.send_message(
            embed=build_alibi_embed(), view=AlibiView(self), ephemeral=True
        )

    @app_commands.command(name="обвинить", description="Назвать подозреваемого и причину ⚖️")
    @app_commands.guild_only()
    @app_commands.describe(suspect="Кого обвиняешь", reason="Почему")
    @app_commands.autocomplete(suspect=suspect_autocomplete, reason=reason_autocomplete)
    @app_commands.checks.cooldown(1, 5.0, key=lambda i: (i.guild_id, i.user.id))
    async def accuse_cmd(
        self, interaction: discord.Interaction, suspect: str, reason: str
    ):
        await self.handle_accuse(interaction, suspect, reason)

    @app_commands.command(name="профиль", description="Мои очки и прогресс 🎩")
    @app_commands.guild_only()
    @app_commands.checks.cooldown(1, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def profile_cmd(self, interaction: discord.Interaction):
        data = _all()
        cfg = _gcfg(data, interaction.guild_id)
        await interaction.response.send_message(
            embed=build_profile_embed(cfg, interaction.user), ephemeral=True
        )

    @app_commands.command(name="топ", description="Топ детективов сервера 🏆")
    @app_commands.guild_only()
    @app_commands.checks.cooldown(1, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def top_cmd(self, interaction: discord.Interaction):
        data = _all()
        cfg = _gcfg(data, interaction.guild_id)
        await interaction.response.send_message(
            embed=build_top_embed(cfg, interaction.guild), ephemeral=True
        )

    @app_commands.command(name="детектив", description="Хаб дела: доска, досье и обвинение 🧵")
    @app_commands.guild_only()
    @app_commands.checks.cooldown(1, 30.0, key=lambda i: (i.guild_id, i.user.id))
    async def hub_cmd(self, interaction: discord.Interaction):
        await interaction.response.send_message(embed=build_hub_embed(), view=HubView(self))

    @app_commands.command(name="стук", description="Постучать в дверь 🚪")
    @app_commands.guild_only()
    @app_commands.checks.cooldown(1, 60.0, key=lambda i: (i.guild_id, i.user.id))
    async def stuk_cmd(self, interaction: discord.Interaction):
        async with self._lock:
            data = _all()
            cfg = _gcfg(data, interaction.guild_id)
            status, count = core.stuk_mark(cfg, interaction.user.id, STORY)
            save(DATA_FILE, data)
        if status == "first":
            role = await _ensure_role(interaction.guild, STORY["roles"]["stuk"], RED, "Первый стук")
            if role is not None:
                try:
                    await interaction.user.add_roles(role, reason="Первый стук в дверь серверной")
                except discord.HTTPException:
                    log.exception("Не смог выдать роль «Первый стук»")
            await interaction.response.send_message(
                "Ты первый. Дверь холодная, а за ней кто-то дышит. "
                "Роль «Первый стук» — твоя. Никому не говори, что нашёл.",
                ephemeral=True,
            )
        else:
            await interaction.response.send_message(
                "Тишина. Кто-то уже стучал — и ушёл.", ephemeral=True
            )

    # ── Настройка ────────────────────────────────────────────────────────────

    @app_commands.command(name="setup_dedmoroz", description="Настроить детектив «Дед Мороз пропал» 🕵️")
    @app_commands.guild_only()
    @app_commands.describe(channel="Канал для улик и итогов", enabled="Включить или выключить")
    @app_commands.checks.has_permissions(administrator=True)
    async def setup_cmd(
        self,
        interaction: discord.Interaction,
        channel: discord.TextChannel = None,
        enabled: bool = None,
    ):
        data = _all()
        cfg = _gcfg(data, interaction.guild.id)
        target = channel or interaction.channel
        if target is not None:
            cfg["channel_id"] = target.id
        if enabled is None:
            enabled = True
        cfg["enabled"] = bool(enabled)
        save(DATA_FILE, data)

        ch = interaction.guild.get_channel(int(cfg.get("channel_id") or 0)) or target
        if cfg.get("enabled") and not cfg["posted"].get("intro") and core.phase(STORY) != "before":
            try:
                await ch.send(embed=_intro_embed(), view=HubView(self))
                cfg["posted"]["intro"] = True
                save(DATA_FILE, data)
            except discord.HTTPException:
                log.exception("Не смог опубликовать вступление детектива")
        state = "включён" if cfg.get("enabled") else "выключен"
        embed = discord.Embed(
            title="🕵️ Детектив «Дед Мороз пропал»",
            color=COLOR,
            description=(
                f"Статус: **{state}**\n"
                f"Канал: {ch.mention if ch else '—'}\n"
                f"Улики: {core.fmt_dt(core.parse_dt(STORY['evidence'][0]['at']))} — "
                f"{core.fmt_dt(core.parse_dt(STORY['evidence'][-1]['at']))}\n"
                f"Обвинение: с {core.fmt_dt(core.vote_open_at(STORY))}\n"
                f"Финал: {core.fmt_dt(core.results_at(STORY))}"
            ),
        )
        embed.set_footer(text=f"сборка {BUILD} · /детектив")
        await interaction.response.send_message(embed=embed, ephemeral=True)

    # ── Действия ─────────────────────────────────────────────────────────────

    async def open_dossier(self, interaction: discord.Interaction, key: str):
        if key not in core.suspect_map(STORY):
            await interaction.response.send_message("Такого подозреваемого нет.", ephemeral=True)
            return
        if core.phase(STORY) == "before":
            await interaction.response.send_message("Дело ещё не открыто.", ephemeral=True)
            return
        async with self._lock:
            data = _all()
            cfg = _gcfg(data, interaction.guild_id)
            core.award_dossier(cfg, interaction.user.id, key)
            save(DATA_FILE, data)
        await interaction.response.send_message(embed=build_dossier_embed(key), ephemeral=True)

    async def open_interrogation(self, interaction: discord.Interaction, key: str):
        if core.phase(STORY) == "before":
            await interaction.response.send_message("Дело ещё не открыто.", ephemeral=True)
            return
        data = _all()
        cfg = _gcfg(data, interaction.guild_id)
        row = core.progress(cfg, interaction.user.id)
        asked = (row["interrogation"].get(key) or {}).get("themes", [])
        allowed = core.interrogation_allowed(STORY, asked)
        row_suspect = core.suspect_map(STORY)[key]
        embed = discord.Embed(
            title=f"🔎 Допрос · {row_suspect['emoji']} {row_suspect['name']}",
            color=COLOR,
            description="Выбери тему. Каждая тема — свои факты, оговорки и туман.",
        )
        locked = core.interrogation_locked(STORY, asked)
        if locked:
            embed.add_field(
                name="Закрыто",
                value="\n".join(f"**{THEME_TITLES[t]}** — {why}" for t, why in locked),
                inline=False,
            )
        await interaction.response.send_message(
            embed=embed, view=ThemeView(self, key, allowed), ephemeral=True
        )

    async def deliver_interrogation(self, interaction: discord.Interaction, key: str, theme: str):
        if key not in core.suspect_map(STORY):
            await interaction.response.send_message("Такого подозреваемого нет.", ephemeral=True)
            return
        data = _all()
        cfg = _gcfg(data, interaction.guild_id)
        row = core.progress(cfg, interaction.user.id)
        asked = (row["interrogation"].get(key) or {}).get("themes", [])
        allowed = core.interrogation_allowed(STORY, asked)
        if theme not in allowed:
            why = dict(core.interrogation_locked(STORY, asked)).get(theme, "ещё закрыто")
            await interaction.response.send_message(
                f"Тема «{THEME_TITLES.get(theme, theme)}» пока закрыта: {why}.",
                ephemeral=True,
            )
            return
        text = core.suspect_map(STORY)[key]["interrogation"][theme]
        async with self._lock:
            data = _all()
            cfg = _gcfg(data, interaction.guild_id)
            core.record_interrogation(cfg, interaction.user.id, key, theme)
            save(DATA_FILE, data)
        await interaction.response.send_message(
            embed=build_interrogation_embed(key, theme, text), ephemeral=True
        )

    async def answer_daily(self, interaction: discord.Interaction, day: int, index: int):
        if core.phase(STORY) == "before":
            await interaction.response.send_message("Дело ещё не открыто.", ephemeral=True)
            return
        async with self._lock:
            data = _all()
            cfg = _gcfg(data, interaction.guild_id)
            fresh = core.record_daily_answer(cfg, interaction.user.id, day, index)
            save(DATA_FILE, data)
        if fresh:
            await interaction.response.send_message(
                "Ответ принят. Верный вариант и очки — в разборе завтра.", ephemeral=True
            )
        else:
            await interaction.response.send_message(
                "Ты уже отвечал(а) на этот вопрос. Ответ не меняется.", ephemeral=True
            )

    async def submit_alibi(self, interaction: discord.Interaction, marked: list):
        if core.phase(STORY) == "before":
            await interaction.response.send_message("Дело ещё не открыто.", ephemeral=True)
            return
        async with self._lock:
            data = _all()
            cfg = _gcfg(data, interaction.guild_id)
            fresh = core.submit_alibi(cfg, interaction.user.id, marked)
            save(DATA_FILE, data)
        if fresh:
            await interaction.response.send_message(
                f"Принято: отмечено {len(marked)}. Проверка и очки — только в финале.",
                ephemeral=True,
            )
        else:
            await interaction.response.send_message(
                "Ты уже сдавал(а) алиби. Изменить нельзя.", ephemeral=True
            )

    async def handle_accuse(
        self, interaction: discord.Interaction, suspect: str, reason: str
    ):
        if interaction.guild_id is None:
            await interaction.response.send_message("Обвинять можно только на сервере.", ephemeral=True)
            return
        async with self._lock:
            data = _all()
            cfg = _gcfg(data, interaction.guild_id)
            ok, message = core.accuse(cfg, interaction.user.id, suspect, reason, STORY)
            if ok:
                save(DATA_FILE, data)
        await interaction.response.send_message(message, ephemeral=True)

    async def open_accuse(self, interaction: discord.Interaction):
        if not core.voting_open(STORY):
            await interaction.response.send_message(
                f"Обвинение откроется {core.fmt_dt(core.vote_open_at(STORY))}.",
                ephemeral=True,
            )
            return
        await interaction.response.send_message(
            embed=build_accuse_embed(), view=AccuseView(self), ephemeral=True
        )

    # ── Ошибки ───────────────────────────────────────────────────────────────

    async def cog_app_command_error(self, interaction: discord.Interaction, error):
        if isinstance(error, app_commands.CommandOnCooldown):
            msg = f"Рано 🙂 Подожди {error.retry_after:.0f} с."
        elif isinstance(error, app_commands.MissingPermissions):
            msg = "Нужны права администратора."
        else:
            log.error("Ошибка команды детектива", exc_info=error)
            msg = "Что-то пошло не так — попробуй ещё раз."
        if interaction.response.is_done():
            await interaction.followup.send(msg, ephemeral=True)
        else:
            await interaction.response.send_message(msg, ephemeral=True)

    # ── Фоновые задачи ───────────────────────────────────────────────────────

    @tasks.loop(seconds=60)
    async def _tick(self):
        if STORY is None:
            return
        try:
            now = core.now()
            for guild in list(self.bot.guilds):
                data = _all()
                cfg = _gcfg(data, guild.id)
                if not cfg.get("enabled") or not cfg.get("channel_id"):
                    continue
                channel = guild.get_channel(int(cfg["channel_id"]))
                if channel is None:
                    continue
                await self._publish_intro(data, cfg, channel, now)
                await self._publish_evidence(data, cfg, channel, now)
                await self._publish_scenes(data, cfg, channel, now)
                await self._publish_questions(data, cfg, channel, now)
                await self._publish_hearing(data, cfg, channel, now)
                await self._publish_results(data, guild, cfg, channel, now)
        except Exception:
            log.exception("Тик детектива упал")

    @_tick.before_loop
    async def _before_tick(self):
        await self.bot.wait_until_ready()

    async def _publish_intro(self, data, cfg, channel, now):
        if core.phase(STORY, now) == "before" or cfg["posted"].get("intro"):
            return
        try:
            await channel.send(embed=_intro_embed(), view=HubView(self))
        except discord.HTTPException:
            log.exception("Не смог опубликовать вступление")
            return
        cfg["posted"]["intro"] = True
        save(DATA_FILE, data)

    async def _publish_evidence(self, data, cfg, channel, now):
        posted = cfg["posted"].setdefault("evidence", [])
        due = [
            item
            for item in STORY["evidence"]
            if core.evidence_at(STORY, item) <= now and item["index"] not in posted
        ]
        for position, item in enumerate(due):
            embed = build_evidence_embed(item)
            if position < len(due) - 1:
                embed.set_footer(text="Запоздалая запись · сборка " + BUILD)
            try:
                await channel.send(embed=embed)
            except discord.HTTPException:
                log.exception("Не смог опубликовать улику %s", item["index"])
                continue
            posted.append(item["index"])
            save(DATA_FILE, data)
            if item["index"] == len(STORY["evidence"]):
                try:
                    await channel.send(embed=build_accuse_embed(), view=AccuseView(self))
                except discord.HTTPException:
                    log.exception("Не смог открыть обвинение")

    async def _publish_scenes(self, data, cfg, channel, now):
        posted = cfg["posted"].setdefault("scenes", [])
        for item in STORY["scenes"]:
            if core.parse_dt(item["at"]) > now or int(item["day"]) in posted:
                continue
            try:
                await channel.send(embed=build_scene_embed(item))
            except discord.HTTPException:
                log.exception("Не смог опубликовать сцену %s", item["day"])
                continue
            posted.append(int(item["day"]))
            save(DATA_FILE, data)

    async def _publish_questions(self, data, cfg, channel, now):
        posted = cfg["posted"].setdefault("questions", [])
        recapped = cfg["posted"].setdefault("recap", [])
        due = [
            item
            for item in STORY["questions"]
            if core.parse_dt(item["at"]) <= now and int(item["day"]) not in posted
        ]
        if not due:
            return
        due.sort(key=lambda item: int(item["day"]))
        if len(due) > 1:
            # Бот был офлайн: старые вопросы задним числом не заваливают канал.
            for item in due[:-1]:
                posted.append(int(item["day"]))
                recapped.append(int(item["day"]))
            save(DATA_FILE, data)
        target = due[-1]
        for item in list(STORY["questions"]):
            day = int(item["day"])
            if day == int(target["day"]) or day not in posted or day in recapped:
                continue
            votes = core.award_daily(cfg, day, STORY)
            try:
                await channel.send(embed=build_recap_embed(item, [(c, ok) for _uid, c, ok in votes]))
            except discord.HTTPException:
                log.exception("Не смог опубликовать разбор %s", day)
                continue
            recapped.append(day)
            save(DATA_FILE, data)
        try:
            await channel.send(
                embed=build_question_embed(target),
                view=DailyView(self, int(target["day"]), target),
            )
        except discord.HTTPException:
            log.exception("Не смог опубликовать вопрос дня %s", target["day"])
            return
        posted.append(int(target["day"]))
        save(DATA_FILE, data)

    async def _publish_hearing(self, data, cfg, channel, now):
        if now < core.hearing_at(STORY) or now >= core.results_at(STORY):
            return
        if cfg["posted"].get("hearing"):
            return
        lines = [f"**{_spectator_name(STORY, s['key'])}:** *{s['hear']}*" for s in _suspects()]
        embed = discord.Embed(
            title="🏛️ Заседание · последнее слово",
            color=COLOR,
            description="\n\n".join(lines),
        )
        embed.set_footer(text=f"Обвинение — до {core.fmt_dt(core.results_at(STORY))} · сборка {BUILD}")
        try:
            await channel.send(embed=embed)
        except discord.HTTPException:
            log.exception("Не смог опубликовать заседание")
            return
        cfg["posted"]["hearing"] = True
        save(DATA_FILE, data)

    async def _publish_results(self, data, guild, cfg, channel, now):
        if now < core.results_at(STORY) or cfg["posted"].get("results"):
            return
        cfg["posted"]["results"] = True
        save(DATA_FILE, data)

        stats = core.score_all(STORY, cfg)
        win_ids = core.winners(cfg, STORY)

        detective = await _ensure_role(
            guild, STORY["roles"]["detective"], COLOR, "Раскрыл дело «Дед Мороз пропал»"
        )
        names = {}
        for uid in win_ids:
            member = guild.get_member(int(uid))
            if member is None:
                continue
            names[uid] = member.display_name
            if detective is not None:
                try:
                    await member.add_roles(detective, reason="Дело раскрыто")
                except discord.HTTPException:
                    log.exception("Не смог выдать роль детектива %s", member.id)

        top_rows = core.top(cfg, 3)
        if top_rows:
            best_uid = top_rows[0][0]
            best_member = guild.get_member(int(best_uid))
            best_role = await _ensure_role(
                guild, STORY["roles"]["best"], GOLD, "Лучший детектив сезона"
            )
            if best_member is not None and best_role is not None:
                try:
                    await best_member.add_roles(best_role, reason="Топ-1 детективов")
                except discord.HTTPException:
                    log.exception("Не смог выдать роль лучшего детектива")

        for knock in STORY["truth"]["knocks"]:
            try:
                await channel.send(knock)
                await asyncio.sleep(1.5)
            except discord.HTTPException:
                log.exception("Не смог постучать")

        truth = STORY["truth"]
        embed = discord.Embed(
            title="⚖️ Дело закрыто",
            color=GOLD,
            description=(
                f"**Признание:** {truth['confession']}\n\n"
                f"**Вердикт:** {truth['verdict']}\n\n"
                + "\n".join(truth["scene"])
                + f"\n\n**Эпилог:** {truth['epilogue']}"
            ),
        )
        embed.add_field(
            name=f"Раскрыли дело ({len(names)})",
            value="\n".join(f"🕵️ {name}" for name in names.values()) or "Никто. В следующем году повезёт.",
            inline=False,
        )
        if top_rows:
            top_text = []
            for index, (uid, points) in enumerate(top_rows, start=1):
                member = guild.get_member(int(uid))
                name = member.display_name if member else f"детектив {uid}"
                top_text.append(f"**{index}.** {name} — {points}")
            embed.add_field(name="Топ-3", value="\n".join(top_text), inline=False)
        stuk_count = int((cfg.get("stuk") or {}).get("count") or 0)
        if stuk_count:
            embed.add_field(
                name="Стук",
                value=f"В дверь стучали {stuk_count} раз. Первого никто не видел.",
                inline=False,
            )
        embed.set_footer(text=f"сборка {BUILD} · дело NC-2026-12")
        try:
            await channel.send(embed=embed)
        except discord.HTTPException:
            log.exception("Не смог опубликовать итоги")


# ── Мелочи ───────────────────────────────────────────────────────────────────


def _intro_embed() -> discord.Embed:
    embed = discord.Embed(
        title=STORY["intro"]["title"],
        color=GOLD,
        description=STORY["intro"]["text"],
    )
    embed.add_field(name="Вопрос дела", value=STORY["intro"]["question"], inline=False)
    embed.add_field(name="Как играть", value=STORY["intro"]["rules"], inline=False)
    embed.add_field(
        name="Подозреваемые",
        value=" · ".join(f"{s['emoji']} {s['name']} — {s['role']}" for s in _suspects()),
        inline=False,
    )
    embed.set_footer(text=f"сборка {BUILD} · /дело · /детектив")
    return embed


async def _ensure_role(guild: discord.Guild, name: str, color: int, reason: str):
    role = discord.utils.get(guild.roles, name=name)
    if role is not None:
        return role
    try:
        return await guild.create_role(name=name, color=discord.Color(color), reason=reason)
    except discord.HTTPException:
        log.exception("Не смог создать роль %s", name)
        return None


async def setup(bot: commands.Bot):
    if STORY is None:
        raise core.StoryError(
            "нет сюжета: положите data/dedmoroz_story.json или задайте DEDMOROZ_KEY"
        )
    await bot.add_cog(DedMoroz(bot))
