# -*- coding: utf-8 -*-
"""Проверка квеста «Кто украл подарки» без Discord."""

import asyncio
import datetime
import io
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

storage.DATA_DIR = os.path.join(tempfile.mkdtemp(prefix="rooms_quest_"), "data")

from cogs import quest as q

fails = []


def check(name, cond, extra=""):
    print(("OK   " if cond else "FAIL ") + name + (f"  {extra}" if extra else ""))
    if not cond:
        fails.append(name)


def at(day, hour, minute=0):
    return datetime.datetime(2026, 12, day, hour, minute, tzinfo=q.MSK)


# ── Данные ───────────────────────────────────────────────────────────────────

keys = [key for key, _, _ in q.SUSPECTS]
check("six suspects", len(q.SUSPECTS) == 6)
check("unique keys", len(set(keys)) == 6)
check("culprit exists", q.CULPRIT in keys)
check("five evidence", len(q.EVIDENCE) == 5)
check("five days", len(q.EVIDENCE_DAYS) == 5)
check("evidence non-empty", all(e.strip() for e in q.EVIDENCE))
check("hearing for all", all(key in q.HEARING_LINES for key in keys))
check("hearing non-empty", all(q.HEARING_LINES[key].strip() for key in keys))
check("confession non-empty", bool(q.CONFESSION.strip()))

# ── Фазы ─────────────────────────────────────────────────────────────────────

check("phase before", q.phase(at(12, 20)) == "before")
check("phase early day", q.phase(at(13, 18, 59)) == "before")
check("phase first evidence", q.phase(at(13, 19)) == "evidence")
check("phase mid evidence", q.phase(at(15, 20)) == "evidence")
check("phase last evidence", q.phase(at(17, 23)) == "evidence")
check("phase hearing", q.phase(at(18, 18, 30)) == "hearing")
check("phase vote", q.phase(at(18, 19, 30)) == "vote")
check("phase results", q.phase(at(18, 21)) == "results")
check("phase after", q.phase(at(25, 12)) == "results")

check("opened none", q.opened_evidence(at(12, 23)) == [])
check("opened first", q.opened_evidence(at(13, 19)) == [13])
check("opened three", q.opened_evidence(at(15, 19)) == [13, 14, 15])
check("opened all", q.opened_evidence(at(17, 19)) == [13, 14, 15, 16, 17])

check("vote closed before", q.voting_open(at(18, 18, 59)) is False)
check("vote open", q.voting_open(at(18, 19)) is True)
check("vote open late", q.voting_open(at(18, 20, 59)) is True)
check("vote closed after", q.voting_open(at(18, 21)) is False)

# ── Обвинение ────────────────────────────────────────────────────────────────

cfg = {"accused": {}, "posted": {}}
ok, msg = q.accuse(cfg, 1, "elf", at(18, 18, 30))
check("accuse before vote refused", ok is False)
check("accuse before vote text", "закрыто" in msg.lower(), msg)
check("accuse before vote no record", cfg["accused"] == {})

ok, msg = q.accuse(cfg, 1, "elf", at(18, 19, 10))
check("accuse accepted", ok is True, msg)
check("accuse record", cfg["accused"] == {"1": "elf"}, str(cfg["accused"]))

ok, msg = q.accuse(cfg, 1, "deer", at(18, 19, 20))
check("accuse twice refused", ok is False)
check("accuse twice keeps first", cfg["accused"]["1"] == "elf")

ok, _ = q.accuse(cfg, 2, "deer", at(18, 19, 30))
check("accuse other ok", ok is True)

ok, msg = q.accuse(cfg, 3, "nobody", at(18, 19, 30))
check("accuse unknown refused", ok is False)

ok, msg = q.accuse(cfg, 4, "elf", at(18, 21, 1))
check("accuse after close refused", ok is False)

check("winners", q.winners(cfg) == ["1"], str(q.winners(cfg)))

# ── Эмбеды ───────────────────────────────────────────────────────────────────

first = q.build_evidence_embed(13)
check("evidence title", "Улика 1/5" in first.title, first.title)
check("evidence text", first.description == q.EVIDENCE[0])
check("evidence footer", "сборка" in (first.footer.text or ""))

hearing = q.build_hearing_embed("elf")
check("hearing title", "Эльф" in hearing.title, hearing.title)
check("hearing text", q.HEARING_LINES["elf"] in hearing.description)

vote = q.build_vote_embed()
check("vote title", "Пора обвинять" in vote.title)
check("vote lists all", all(name in vote.description for _, name, _ in q.SUSPECTS))
check("vote deadline", any("21:00" in f.value for f in vote.fields))

case_before = q.build_case_embed(at(12, 20))
check("case before", "не открыто" in case_before.description, case_before.description)

case_mid = q.build_case_embed(at(15, 19))
check("case counter", "3/5" in case_mid.title, case_mid.title)
check("case open evidence", q.EVIDENCE[0] in case_mid.description)
check("case closed evidence", "Откроется" in case_mid.description)
check("case suspects", any("Подозреваемые" == f.name for f in case_mid.fields))

case_vote = q.build_case_embed(at(18, 19, 30))
check("case vote status", any("Обвинение открыто" in f.value for f in case_vote.fields))

verdict = q.build_verdict_embed({"1": "Маша"}, ["1"])
check("verdict culprit", "Эльф" in verdict.title, verdict.title)
check("verdict confession", q.CONFESSION in verdict.description)
check("verdict winners", any("Маша" in f.value for f in verdict.fields))

verdict_empty = q.build_verdict_embed({}, [])
check("verdict no winners", any("Никто" in f.value for f in verdict_empty.fields))

# ── Диплом ───────────────────────────────────────────────────────────────────

buf = q.make_diploma("Маша")
raw = buf.getvalue()
check("diploma png", raw[:8] == b"\x89PNG\r\n\x1a\n")
check("diploma size", len(raw) > 10_000, str(len(raw)))
from PIL import Image

img = Image.open(io.BytesIO(raw))
check("diploma dims", img.size == (900, 620), str(img.size))

check("safe name strips emoji", q._safe_name("Маша 🎄") == "Маша")
check("safe name fallback", q._safe_name("🎄🎄") == "Детектив")
check("safe name limit", len(q._safe_name("я" * 60)) == 24)

# ── Кнопки ───────────────────────────────────────────────────────────────────

view = q.AccuseView(None, 4242)
check("six buttons", len(view.children) == 6, str(len(view.children)))
check("button rows", {b.row for b in view.children} == {0, 1})
check("unique custom ids", len({b.custom_id for b in view.children}) == 6)
check(
    "custom id format",
    all(b.custom_id.startswith("quest_accuse:4242:") for b in view.children),
)

# ── Команды ──────────────────────────────────────────────────────────────────

async def load_cog():
    import discord
    from discord.ext import commands

    bot = commands.Bot(command_prefix="!", intents=discord.Intents.default())
    await bot.load_extension("cogs.quest")
    return bot


bot = asyncio.run(load_cog())
names = {c.name for c in bot.tree.get_commands()}
check("commands load", {"дело", "обвинить", "setup_quest"} <= names, str(sorted(names)))

accuse_cmd = bot.tree.get_command("обвинить")
param = next((p for p in accuse_cmd.parameters if p.name == "suspect"), None)
check("accuse choices", param is not None and len(param.choices or []) == 6)
check("accuse required", param is not None and param.required is True)

# ── Кодировка ────────────────────────────────────────────────────────────────

src = open(os.path.join(BASE, "cogs", "quest.py"), encoding="utf-8").read()
cjk = len(re.findall(r"[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7af]", src))
check("no CJK", cjk == 0, str(cjk))
check("cyrillic ok", "Кто украл подарки" in src)

print(f"\nВсего провалов: {len(fails)}")
if fails:
    print("Провалились: " + ", ".join(fails))
    sys.exit(1)
