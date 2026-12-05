# -*- coding: utf-8 -*-
"""Проверка тизер-кога /шёпот без Discord."""

import asyncio
import datetime
import os
import re
import sys
import tempfile

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

import storage

storage.DATA_DIR = os.path.join(tempfile.mkdtemp(prefix="rooms_teaser_"), "data")

from cogs import teaser as t

fails = []


def check(name, cond, extra=""):
    print(("OK   " if cond else "FAIL ") + name + (f"  {extra}" if extra else ""))
    if not cond:
        fails.append(name)


def at(year, month, day, hour=12):
    return datetime.datetime(year, month, day, hour, tzinfo=t.MSK)


# ── Даты ─────────────────────────────────────────────────────────────────────

check("start configured", t.QUEST_START == at(2026, 12, 13, 19))
check("offsets ordered", list(t.OFFSETS) == sorted(t.OFFSETS, reverse=True))
check("records eight", len(t.RECORDS) == len(t.OFFSETS) == 8)
check("records non-empty", all(r.strip() for r in t.RECORDS))

check("dec 5 quiet", t.opened(at(2026, 12, 5)) == 0, str(t.opened(at(2026, 12, 5))))
check("dec 6 first", t.opened(at(2026, 12, 6)) == 1)
check("dec 7 second", t.opened(at(2026, 12, 7)) == 2)
check("dec 8 third", t.opened(at(2026, 12, 8)) == 3)
check("dec 9 fourth", t.opened(at(2026, 12, 9)) == 4)
check("dec 10 fifth", t.opened(at(2026, 12, 10)) == 5)
check("dec 11 sixth", t.opened(at(2026, 12, 11)) == 6)
check("dec 12 seventh", t.opened(at(2026, 12, 12)) == 7)
check("dec 13 all", t.opened(at(2026, 12, 13)) == 8)
check("after start all", t.opened(at(2026, 12, 25)) == 8)
check("before season quiet", t.opened(at(2026, 11, 1)) == 0)

check("next from quiet", t.next_record_date(at(2026, 12, 5)) == datetime.date(2026, 12, 6))
check("next after first", t.next_record_date(at(2026, 12, 6)) == datetime.date(2026, 12, 7))
check("next before start", t.next_record_date(at(2026, 12, 12)) == datetime.date(2026, 12, 13))
check("next at start", t.next_record_date(at(2026, 12, 13)) is None)
check("days until", t.days_until(at(2026, 12, 6)) == 7)

# ── Эмбед ────────────────────────────────────────────────────────────────────

quiet = t.build_teaser_embed(at(2026, 12, 5))
check("quiet title", quiet.title == "🕯️ Шёпот", quiet.title)
check("quiet date", "06.12" in quiet.description, quiet.description)
check("quiet footer", "тизер" in (quiet.footer.text or "").lower())

first = t.build_teaser_embed(at(2026, 12, 6), heard=3)
check("first counter", first.title == "🕯️ Шёпот · 1/8", first.title)
check("first text", first.description == t.RECORDS[0])
check("first heard", any(f.name == "Уже слышали" and f.value == "3" for f in first.fields))
check("first next", any(f.name == "Следующая запись" and f.value == "07.12" for f in first.fields))

third = t.build_teaser_embed(at(2026, 12, 8), heard=1)
check("third counter", third.title == "🕯️ Шёпот · 3/8", third.title)
check("third text", third.description == t.RECORDS[2])
check("third next", any(f.value == "09.12" for f in third.fields))

final = t.build_teaser_embed(at(2026, 12, 13), heard=9)
check("final counter", final.title == "🕯️ Шёпот · 8/8", final.title)
check("final text", final.description == t.RECORDS[-1])
check("final closed", any(f.name == "Дело" and "детектив" in f.value for f in final.fields))
check("final no next", not any(f.name == "Следующая запись" for f in final.fields))

check("embed color", first.color.value == t.TEASER_COLOR)
check("embed no placeholders", "{" not in first.description and "{" not in quiet.description)

# ── Счётчик услышавших ───────────────────────────────────────────────────────

data = {"heard": {}}
check("heard first", t.mark_heard(data, 7, 100) is True)
check("heard same twice", t.mark_heard(data, 7, 100) is False)
check("heard second", t.mark_heard(data, 7, 200) is True)
check("heard count", t.heard_count(data, 7) == 2, str(t.heard_count(data, 7)))
check("heard other guild", t.heard_count(data, 8) == 0)
check("heard stored as str", data["heard"]["7"] == ["100", "200"], str(data["heard"]))

empty = t._all()
check("all has heard", isinstance(empty.get("heard"), dict))

# ── Команда ──────────────────────────────────────────────────────────────────

async def load_cog():
    import discord
    from discord.ext import commands

    bot = commands.Bot(command_prefix="!", intents=discord.Intents.default())
    await bot.load_extension("cogs.teaser")
    return bot


bot = asyncio.run(load_cog())
names = {c.name for c in bot.tree.get_commands()}
check("command loads", "шёпот" in names, str(sorted(names)))

cmd = bot.tree.get_command("шёпот")
check("command no params", list(cmd.parameters) == [])
check("command guild only", cmd.guild_only is True)

# ── Кодировка ────────────────────────────────────────────────────────────────

src = open(os.path.join(BASE, "cogs", "teaser.py"), encoding="utf-8").read()
cjk = len(re.findall(r"[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7af]", src))
check("no CJK", cjk == 0, str(cjk))
check("cyrillic ok", "Шёпот" in src)

print(f"\nВсего провалов: {len(fails)}")
if fails:
    print("Провалились: " + ", ".join(fails))
    sys.exit(1)
