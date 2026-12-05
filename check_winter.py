# -*- coding: utf-8 -*-
"""Проверка зимнего кога без Discord: ёлка, снежки, загрузка команд."""

import asyncio
import datetime
import os
import re
import sys
import tempfile
from types import SimpleNamespace

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

import storage

storage.DATA_DIR = os.path.join(tempfile.mkdtemp(prefix="rooms_winter_"), "data")

from cogs import winter as w

fails = []


def check(name, cond, extra=""):
    print(("OK   " if cond else "FAIL ") + name + (f"  {extra}" if extra else ""))
    if not cond:
        fails.append(name)


# ── Прогресс ёлки ────────────────────────────────────────────────────────────

check("bar empty", w.progress_bar(0) == "░" * 10)
check("bar half", w.progress_bar(50) == "█" * 5 + "░" * 5)
check("bar full", w.progress_bar(100) == "█" * 10)
check("bar overflow", w.progress_bar(250) == "█" * 10)
check("bar tiny", w.progress_bar(1) == "░" * 10, w.progress_bar(1))

# ── Ёлка: данные ─────────────────────────────────────────────────────────────

data = {"tree": {}, "snow": {}}
tree = w._tree(data, 7, 2026)
check("empty tree", w.tree_stats(tree) == (0, 0))
check("hang first", w.hang_ornament(tree, 5, "🎁", "2026-12-05") is True)
check("hang same day blocked", w.hang_ornament(tree, 5, "⭐", "2026-12-05") is False)
check("hang next day", w.hang_ornament(tree, 5, "⭐", "2026-12-06") is True)
check("hang closed", w.hang_ornament(tree, 6, "❄️", "2026-12-06", allow=False) is False)
check("tree totals", w.tree_stats(tree) == (2, 1), str(w.tree_stats(tree)))
check("tree top", w.top_tree(tree) == [("5", 2)], str(w.top_tree(tree)))
check("recent capped", len(tree["recent"]) <= 5)

for uid in range(10, 16):
    w.hang_ornament(tree, uid, "🍬", "2026-12-06")
check("tree people", w.tree_stats(tree)[1] == 7, str(w.tree_stats(tree)))
check("tree top limit", len(w.top_tree(tree, 3)) == 3)

check("tree reset on new year", w.tree_stats(w._tree(data, 7, 2027)) == (0, 0))

# ── Снежки: данные ───────────────────────────────────────────────────────────

snow = w._snow(data, 7, 2026)
check("empty snow", w.top_snow(snow) == [])
snow["given"]["5"] = 3
snow["given"]["6"] = 1
snow["given"]["7"] = 0
check("snow top", w.top_snow(snow) == [("5", 3), ("6", 1)], str(w.top_snow(snow)))
check("snow reset", w.top_snow(w._snow(data, 7, 2027)) == [])

# ── Эмбед снежка ─────────────────────────────────────────────────────────────

hit = w.build_snow_embed("Маша", "Петя", True, actor_mention="<@1>", target_mention="<@2>")
check("snow hit title", hit.title == "❄️ Снежок")
check("snow hit mentions", "<@1>" in hit.description and "<@2>" in hit.description)
check("snow hit no placeholders", "{a}" not in hit.description and "{b}" not in hit.description)
check("snow hit color", hit.color.value == w.SNOW_COLOR)
check("snow footer build", "сборка" in (hit.footer.text or ""))

miss = w.build_snow_embed("Маша", "Петя", False)
check("snow miss text", "промах" in miss.description or "сугроб" in miss.description or "ёлку" in miss.description, miss.description)

# ── Наборы ───────────────────────────────────────────────────────────────────

check("ornaments eight", len(w.ORNAMENTS) == 8)
check("ornaments unique", len({e for e, _ in w.ORNAMENTS}) == len(w.ORNAMENTS))
check("ornament choices", [c.value for c in w.ORNAMENT_CHOICES] == [e for e, _ in w.ORNAMENTS])
check("snow lines", len(w.SNOW_HIT_LINES) >= 2 and len(w.SNOW_MISS_LINES) >= 2)
check(
    "snow placeholders",
    all("{a}" in line and "{b}" in line for line in w.SNOW_HIT_LINES + w.SNOW_MISS_LINES),
)

# ── Рантайм: бросок снежка ───────────────────────────────────────────────────


class _Sent:
    def __init__(self):
        self.calls = []

    async def send_message(self, content=None, **kw):
        self.calls.append({"content": content, **kw})

    async def edit_message(self, **kw):
        self.calls.append({"edit": True, **kw})

    def is_done(self):
        return False


class _FakeInteraction:
    def __init__(self, uid=1, name="Маша", guild_id=4242, channel_id=555):
        self.response = _Sent()
        self.guild = None
        self.guild_id = guild_id
        self.channel_id = channel_id
        self.user = SimpleNamespace(id=uid, display_name=name, mention=f"<@{uid}>")


class _FakeMember:
    def __init__(self, uid=2, name="Петя", bot=False):
        self.id = uid
        self.display_name = name
        self.bot = bot
        self.mention = f"<@{uid}>"


w._now = lambda: datetime.datetime(2026, 12, 5, 12, 0, tzinfo=w.MSK)
w._rp_disabled = lambda g, c: False

check("snowball gif bundled", os.path.isfile(os.path.join(BASE, "assets", "rp", "snowball.gif")))
check(
    "snowball miss gif bundled",
    os.path.isfile(os.path.join(BASE, "assets", "rp", "snowball_miss.gif")),
)
check(
    "snowball hit gif found",
    w._snow_image(_FakeMember(), _FakeMember(), True).endswith("snowball.gif"),
)
check(
    "snowball miss gif found",
    w._snow_image(_FakeMember(), _FakeMember(), False).endswith("snowball_miss.gif"),
)

image_calls = []


def _record_image(actor, target, hit=True):
    image_calls.append(hit)
    return ""


w._snow_image = _record_image

fake = w.Winter(None)


def _run_throw(itx, member):
    asyncio.run(fake._throw(itx, member))


# Попадание
w.random.random = lambda: 0.0
fake._snow_cd.clear()
itx_hit = _FakeInteraction()
_run_throw(itx_hit, _FakeMember())
sent = itx_hit.response.calls[0]
check("snow sent", sent["embed"].title == "❄️ Снежок")
check("snow auto-delete", sent.get("delete_after") == w.SNOW_DELETE_AFTER)
check("snow reply view", isinstance(sent.get("view"), w.SnowReplyView))
check(
    "snow mentions limited",
    isinstance(sent.get("allowed_mentions"), w.discord.AllowedMentions)
    and sent["allowed_mentions"].everyone is False,
)

snow_data = w._snow(w._all(), 4242, 2026)
check("snow hit counted", w.top_snow(snow_data) == [("1", 1)], str(w.top_snow(snow_data)))
check("snow received counted", snow_data["received"].get("2") == 1)
check("hit gif chosen", image_calls and image_calls[-1] is True, str(image_calls))

# Кулдаун
itx_cd = _FakeInteraction()
_run_throw(itx_cd, _FakeMember(uid=3))
check(
    "snow cooldown",
    itx_cd.response.calls and itx_cd.response.calls[0].get("ephemeral") is True
    and "лепится" in str(itx_cd.response.calls[0].get("content")),
)

# Промах
w.random.random = lambda: 1.0
fake._snow_cd.clear()
itx_miss = _FakeInteraction(uid=4)
_run_throw(itx_miss, _FakeMember(uid=5))
check("snow miss sent", "Снежок" in itx_miss.response.calls[0]["embed"].title)
snow_data = w._snow(w._all(), 4242, 2026)
check("snow miss not counted", snow_data["given"].get("4") is None)
check("miss gif chosen", image_calls and image_calls[-1] is False, str(image_calls))

# Себя и бота — отказ
fake._snow_cd.clear()
itx_self = _FakeInteraction(uid=6)
_run_throw(itx_self, _FakeMember(uid=6))
check("snow self refused", itx_self.response.calls[0].get("ephemeral") is True)
fake._snow_cd.clear()
itx_bot = _FakeInteraction(uid=7)
_run_throw(itx_bot, _FakeMember(uid=8, bot=True))
check("snow bot refused", itx_bot.response.calls[0].get("ephemeral") is True)

# ── Команды ──────────────────────────────────────────────────────────────────

async def load_cog():
    import discord
    from discord.ext import commands

    bt = commands.Bot(command_prefix="!", intents=discord.Intents.default())
    await bt.load_extension("cogs.winter")
    return bt


bt = asyncio.run(load_cog())
names = {c.name for c in bt.tree.get_commands()}
check("commands load", {"ёлка", "снежок", "снежки"} <= names, str(sorted(names)))

tree_cmd = bt.tree.get_command("ёлка")
ornament = next((p for p in tree_cmd.parameters if p.name == "ornament"), None)
check(
    "tree ornament optional",
    ornament is not None and ornament.required is False and len(ornament.choices or []) == 8,
)
snow_cmd = bt.tree.get_command("снежок")
check("snow needs target", any(p.name == "user" and p.required for p in snow_cmd.parameters))

# ── Кодировка ────────────────────────────────────────────────────────────────

src = open(os.path.join(BASE, "cogs", "winter.py"), encoding="utf-8").read()
cjk = len(re.findall(r"[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7af]", src))
check("no CJK", cjk == 0, str(cjk))
check("cyrillic ok", "Ёлка" in src)

print(f"\nВсего провалов: {len(fails)}")
if fails:
    print("Провалились: " + ", ".join(fails))
    sys.exit(1)
