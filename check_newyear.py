# -*- coding: utf-8 -*-
"""Проверка новогоднего кога без Discord: призы, дни, загрузка команд."""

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

TMP = tempfile.mkdtemp(prefix="rooms_ny_")
BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

import storage

storage.DATA_DIR = os.path.join(TMP, "data")

from cogs import newyear as ny

fails = []


def check(name, cond, extra=""):
    print(("OK   " if cond else "FAIL ") + name + (f"  {extra}" if extra else ""))
    if not cond:
        fails.append(name)


def dt(month, day, hour=12, minute=0):
    return datetime.datetime(2026, month, day, hour, minute, tzinfo=ny.MSK)


# ── Дни календаря ────────────────────────────────────────────────────────────

check("advent in december", ny.advent_day(dt(12, 5)) == 5)
check("advent on dec 31", ny.advent_day(dt(12, 31)) == 31)
check("advent not in november", ny.advent_day(dt(11, 30)) is None)
check("advent not in january", ny.advent_day(dt(1, 1)) is None)

check("countdown dec 31", ny.countdown_days(dt(12, 31)) == 1)
check("countdown dec 5", ny.countdown_days(dt(12, 5)) == 27)
check("countdown dec 1", ny.countdown_days(dt(12, 1, 0, 1)) == 31)

# ── Призы ────────────────────────────────────────────────────────────────────

p1 = ny.prize_for_day(1)
check("day 1 is text", p1["kind"] == "text" and bool(p1.get("text")))
p4 = ny.prize_for_day(4)
check("day 4 is role", p4["kind"] == "role" and p4["name"] == "🎄 Ёлочка", p4.get("name", ""))
p8 = ny.prize_for_day(8)
check("day 8 is role", p8["name"] == "❄️ Снежинка", p8.get("name", ""))
p31 = ny.prize_for_day(31)
check("day 31 is star", p31["name"] == "🌟 Звезда бала", p31.get("name", ""))
check("prize for every day", all(ny.prize_for_day(d) for d in range(1, 32)))

# ── Данные ───────────────────────────────────────────────────────────────────

data = {"claims": {"1": {"year": 2025, "users": {"5": [1, 2]}}}}
claims = ny._claims(data, 1, 2026)
check("claims reset on new year", claims["year"] == 2026 and claims["users"] == {})

data2 = {}
cfg = ny._gcfg(data2, 7)
cfg["enabled"] = True
check("guild config stored", data2["guilds"]["7"]["enabled"] is True)

# ── Команды ──────────────────────────────────────────────────────────────────

async def load_cog():
    import discord
    from discord.ext import commands

    bt = commands.Bot(command_prefix="!", intents=discord.Intents.default())
    await bt.load_extension("cogs.newyear")
    return bt


bt = asyncio.run(load_cog())
names = {c.name for c in bt.tree.get_commands()}
check("commands load", {"advent", "setup_newyear"} <= names, str(sorted(names)))
cmds = {c.name: c for c in bt.tree.get_commands()}
check("advent guild only", getattr(cmds["advent"], "guild_only", False))
check("setup has checks", len(cmds["setup_newyear"].checks) >= 1)

# ── Кодировка ────────────────────────────────────────────────────────────────

src = open(os.path.join(BASE, "cogs", "newyear.py"), encoding="utf-8").read()
cjk = len(re.findall(r"[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7af]", src))
check("no CJK", cjk == 0, str(cjk))
check("cyrillic ok", "Новогодний" in src)

print(f"\nВсего провалов: {len(fails)}")
if fails:
    print("Провалились: " + ", ".join(fails))
    sys.exit(1)
