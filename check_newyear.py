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
check("day 1 treat cocoa", p1.get("treat") == "cocoa", str(p1.get("treat")))
p4 = ny.prize_for_day(4)
check("day 4 is role", p4["kind"] == "role" and p4["name"] == "🎄 Ёлочка", p4.get("name", ""))
p8 = ny.prize_for_day(8)
check("day 8 is role", p8["name"] == "❄️ Снежинка", p8.get("name", ""))
p31 = ny.prize_for_day(31)
check("day 31 is star", p31["name"] == "🌟 Звезда бала", p31.get("name", ""))
check("prize for every day", all(ny.prize_for_day(d) for d in range(1, 32)))

check("day 5 treat cookie", ny.prize_for_day(5).get("treat") == "cookie")
check("day 6 treat plaid", ny.prize_for_day(6).get("treat") == "plaid")
check("day 7 treat silence", ny.prize_for_day(7).get("treat") == "silence")
check("day 9 treat olivier", ny.prize_for_day(9).get("treat") == "olivier")
check("day 10 treat sparkler", ny.prize_for_day(10).get("treat") == "sparkler")
check("day 11 wraps to cocoa", ny.prize_for_day(11).get("treat") == "cocoa")

import treats as tr

check("treat order covers all", set(tr.TREAT_ORDER) == set(tr.TREATS))
text_treats = {
    ny.prize_for_day(d)["treat"]
    for d in range(1, 31)
    if ny.prize_for_day(d)["kind"] == "text"
}
check("all treats reachable", text_treats == set(tr.TREAT_ORDER), str(sorted(text_treats)))
check("role days give no treat", ny.treats_from_days([4, 8, 12, 31]) == set())
check(
    "treats from days",
    ny.treats_from_days([1, 2, 3, 5, 6, 7, 9, 10]) == set(tr.TREAT_ORDER),
)

# ── Календарь-картинка ───────────────────────────────────────────────────────

check("calendar state opened", ny.calendar_state(3, {1, 2, 3}, 6) == "opened")
check("calendar state available", ny.calendar_state(6, {1, 2, 3}, 6) == "available")
check("calendar state missed", ny.calendar_state(2, {3}, 6) == "available")
check("calendar state future", ny.calendar_state(7, {1, 2, 3}, 6) == "future")
check("short labels cover treats", set(ny.SHORT_LABELS) == set(tr.TREAT_ORDER))

import io

from PIL import Image

start_buf = ny.make_calendar_image(1, set())
start_bytes = start_buf.getvalue()
check("calendar png", start_bytes.startswith(b"\x89PNG"))
check("calendar dims", Image.open(io.BytesIO(start_bytes)).size == (960, 672))
check("calendar weight", len(start_bytes) > 15000, str(len(start_bytes)))

mid_bytes = ny.make_calendar_image(6, {1, 2, 3, 4, 5}).getvalue()
check("calendar mid changes", mid_bytes != start_bytes)
check("calendar mid weight", len(mid_bytes) > 15000, str(len(mid_bytes)))

late_bytes = ny.make_calendar_image(30, set(range(1, 31))).getvalue()
check("calendar late differs", late_bytes not in (start_bytes, mid_bytes))
all_bytes = ny.make_calendar_image(31, set(range(1, 32))).getvalue()
check("calendar all differs", all_bytes != late_bytes)
check("calendar long guild", ny.make_calendar_image(6, {1}, "🎄 Night Cat 🎄").getvalue().startswith(b"\x89PNG"))
check("calendar no opened", len(ny.make_calendar_image(1, []).getvalue()) > 0)

# ── Эмбед ответа ─────────────────────────────────────────────────────────────

treat_embed = ny.build_advent_embed(6, ny.prize_for_day(6), 5)
check("advent embed title", "Окно 6" in treat_embed.title, treat_embed.title)
check("advent embed prize", "Плед" in treat_embed.description, treat_embed.description)
check("advent embed hint", "/угостить" in treat_embed.description)
check(
    "advent embed counter",
    any(f.name == "Открыто" and f.value == "5 / 31" for f in treat_embed.fields),
)
check("advent embed footer", "одно окно" in (treat_embed.footer.text or ""))

role_embed = ny.build_advent_embed(4, ny.prize_for_day(4), 4)
check("advent embed role", "роль" in role_embed.description, role_embed.description)
check("advent embed role name", "Ёлочка" in role_embed.description)

done_embed = ny.build_advent_embed(None, None, 31)
check("advent embed done", "завтра" in done_embed.description, done_embed.description)
check("advent embed done counter", any(f.value == "31 / 31" for f in done_embed.fields))


# ── Сезон ────────────────────────────────────────────────────────────────────

check("season december", ny.in_season(dt(12, 1)))
check("season january 14", ny.in_season(dt(1, 14)))
check("season january 15 closed", not ny.in_season(dt(1, 15)))
check("season november closed", not ny.in_season(dt(11, 30)))
check(
    "season year december",
    ny.season_year(datetime.datetime(2026, 12, 3, tzinfo=ny.MSK)) == 2026,
)
check(
    "season year january is previous",
    ny.season_year(datetime.datetime(2027, 1, 3, tzinfo=ny.MSK)) == 2026,
)

# ── Данные ───────────────────────────────────────────────────────────────────

data = {"claims": {"1": {"year": 2025, "users": {"5": [1, 2]}}}}
claims = ny._claims(data, 1, 2026)
check("claims reset on new year", claims["year"] == 2026 and claims["users"] == {})

data2 = {}
cfg = ny._gcfg(data2, 7)
cfg["enabled"] = True
check("guild config stored", data2["guilds"]["7"]["enabled"] is True)

# user_treats: сезон + год + реальные дни
orig_all = ny._all
ny._all = lambda: {"claims": {"7": {"year": 2026, "users": {"5": [1, 4, 5]}}}}
check("user treats unlocked", ny.user_treats(7, 5, dt(12, 10)) == {"cocoa", "cookie"})
check("user treats off season", ny.user_treats(7, 5, dt(11, 30)) == set())
check(
    "user treats other year",
    ny.user_treats(7, 5, datetime.datetime(2027, 12, 10, tzinfo=ny.MSK)) == set(),
)
check("user treats unknown user", ny.user_treats(7, 99, dt(12, 10)) == set())
ny._all = orig_all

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

treat_src = open(os.path.join(BASE, "treats.py"), encoding="utf-8").read()
cjk_treats = len(
    re.findall(r"[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7af]", treat_src)
)
check("no CJK treats", cjk_treats == 0, str(cjk_treats))
check("cyrillic treats", "какао" in treat_src)

print(f"\nВсего провалов: {len(fails)}")
if fails:
    print("Провалились: " + ", ".join(fails))
    sys.exit(1)
