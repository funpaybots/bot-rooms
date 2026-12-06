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
check("eight evidence", len(q.EVIDENCE) == 8)
check("eight days", len(q.EVIDENCE_DAYS) == 8)
check("seven scenes", len(q.SCENE_DAYS) == 7 and len(q.SCENES) == 7)
check("evidence non-empty", all(e.strip() for e in q.EVIDENCE))
check("hearing for all", all(key in q.HEARING_LINES for key in keys))
check("hearing non-empty", all(q.HEARING_LINES[key].strip() for key in keys))
check("confession non-empty", bool(q.CONFESSION.strip()))

# ── Фазы ─────────────────────────────────────────────────────────────────────

check("phase before", q.phase(at(12, 20)) == "before")
check("phase early day", q.phase(at(13, 18, 59)) == "before")
check("phase first evidence", q.phase(at(13, 19)) == "evidence")
check("phase mid evidence", q.phase(at(20, 20)) == "evidence")
check("phase last evidence", q.phase(at(27, 23)) == "evidence")
check("phase hearing", q.phase(at(28, 18, 30)) == "hearing")
check("phase vote", q.phase(at(28, 19, 30)) == "vote")
check("phase vote late", q.phase(at(30, 23)) == "vote")
check("phase results", q.phase(at(31, 21)) == "results")
check(
    "phase after",
    q.phase(datetime.datetime(2027, 1, 1, 0, 5, tzinfo=q.MSK)) == "results",
)

check("opened none", q.opened_evidence(at(12, 23)) == [])
check("opened first", q.opened_evidence(at(13, 19)) == [13])
check("opened three", q.opened_evidence(at(17, 19)) == [13, 15, 17])
check(
    "opened all",
    q.opened_evidence(at(27, 19)) == [13, 15, 17, 19, 21, 23, 25, 27],
)

check("vote closed before", q.voting_open(at(28, 18, 59)) is False)
check("vote open", q.voting_open(at(28, 19)) is True)
check("vote open late", q.voting_open(at(30, 20, 59)) is True)
check("vote closed after", q.voting_open(at(31, 21)) is False)

# ── Обвинение ────────────────────────────────────────────────────────────────

cfg = {"accused": {}, "posted": {}}
ok, msg = q.accuse(cfg, 1, "elf", at(28, 18, 30))
check("accuse before vote refused", ok is False)
check("accuse before vote text", "закрыто" in msg.lower(), msg)
check("accuse before vote no record", cfg["accused"] == {})

ok, msg = q.accuse(cfg, 1, "elf", at(28, 19, 10))
check("accuse accepted", ok is True, msg)
check("accuse record", cfg["accused"] == {"1": "elf"}, str(cfg["accused"]))

ok, msg = q.accuse(cfg, 1, "deer", at(28, 19, 20))
check("accuse twice refused", ok is False)
check("accuse twice keeps first", cfg["accused"]["1"] == "elf")

ok, _ = q.accuse(cfg, 2, "deer", at(28, 19, 30))
check("accuse other ok", ok is True)

ok, msg = q.accuse(cfg, 3, "nobody", at(28, 19, 30))
check("accuse unknown refused", ok is False)

ok, msg = q.accuse(cfg, 4, "elf", at(31, 21, 1))
check("accuse after close refused", ok is False)

check("winners", q.winners(cfg) == ["1"], str(q.winners(cfg)))

# ── Эмбеды ───────────────────────────────────────────────────────────────────

first = q.build_evidence_embed(13)
check("evidence title", "Улика 1/8" in first.title, first.title)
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

case_mid = q.build_case_embed(at(17, 19))
check("case counter", "3/8" in case_mid.title, case_mid.title)
check("case open evidence", q.EVIDENCE[0] in case_mid.description)
check("case closed evidence", "Откроется" in case_mid.description)
check("case suspects", any("Подозреваемые" == f.name for f in case_mid.fields))

case_vote = q.build_case_embed(at(28, 19, 30))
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

# ── Допросы и досье ──────────────────────────────────────────────────────────

check("interrogations for all", all(key in q.INTERROGATIONS for key in keys))
check("three lines each", all(len(q.INTERROGATIONS[key]) == 3 for key in keys))
check("lines non-empty", all(all(line.strip() for line in q.INTERROGATIONS[key]) for key in keys))

icfg = {"interrogations": {}}
line1, shown1, done1 = q.next_line(icfg, 5, "elf")
check("interrogation first", line1 == q.INTERROGATIONS["elf"][0] and shown1 == 1 and done1 is False)
line2, shown2, _ = q.next_line(icfg, 5, "elf")
line3, shown3, _ = q.next_line(icfg, 5, "elf")
line4, shown4, done4 = q.next_line(icfg, 5, "elf")
check("interrogation second", line2 == q.INTERROGATIONS["elf"][1] and shown2 == 2)
check("interrogation third", line3 == q.INTERROGATIONS["elf"][2] and shown3 == 3)
check("interrogation done", line4 is None and done4 is True and shown4 == 3)
check("interrogation per user", q.next_line(icfg, 6, "elf")[0] == q.INTERROGATIONS["elf"][0])
check("interrogation unknown", q.next_line(icfg, 5, "nobody")[0] is None)

check("dossiers for all", all(key in q.DOSSIERS for key in keys))
for key in keys:
    row = q.DOSSIERS[key]
    check(f"dossier fields {key}", all(row.get(field) for field in ("who", "motive", "alibi", "quote")))
    check(f"dossier embed {key}", len(q.build_dossier_embed(key).fields) == 3)

int_embed = q.build_interrogation_embed("elf", q.INTERROGATIONS["elf"][0], 1)
check("interrogation title", "Допрос" in int_embed.title)
check("interrogation footer", "1/3" in (int_embed.footer.text or ""))

# ── Опросы, свидетель, эпилог ────────────────────────────────────────────────

poll = q.build_evidence_poll(13)
check("poll question", "улика 1" in poll.question, poll.question)
check("poll six answers", len(poll.answers) == 6, str(len(poll.answers)))
check("poll duration", poll.duration == datetime.timedelta(hours=24))

check("secret empty", q.choose_secret([]) is None)
check("secret picks", q.choose_secret(["1", "2"]) in {"1", "2"})
check("secret excludes", q.choose_secret(["1"], exclude=["1"]) is None)
check("secret embed", "Тайный свидетель" in q.build_secret_embed().title)
check("secret text", q.SECRET_NOTE in q.build_secret_embed().description)

epilogue = q.build_epilogue_embed()
check("epilogue title", "Эпилог" in epilogue.title)
check("epilogue text", q.EPILOGUE in epilogue.description)

# ── Картинки улик ────────────────────────────────────────────────────────────

for day in q.EVIDENCE_DAYS:
    raw = q.make_evidence_image(day).getvalue()
    ok = raw[:8] == b"\x89PNG\r\n\x1a\n" and len(raw) > 8_000
    check(f"evidence image {day}", ok, str(len(raw)))
    if ok:
        check(f"evidence dims {day}", Image.open(io.BytesIO(raw)).size == (900, 520))

check("eight captions", len(q.EVIDENCE_CAPTIONS) == len(q.EVIDENCE) == 8)

# ── Сцены между уликами ──────────────────────────────────────────────────────

check("scenes on off days", all(day not in q.EVIDENCE_DAYS for day in q.SCENE_DAYS))
check("scenes data", all(day in q.SCENES for day in q.SCENE_DAYS))
check("scenes non-empty", all(t.strip() and s.strip() for t, s in q.SCENES.values()))
scene_embed = q.build_scene_embed(14)
check("scene title", scene_embed.title == q.SCENES[14][0], scene_embed.title)
check("scene text", scene_embed.description == q.SCENES[14][1])
check("scene footer", "сборка" in (scene_embed.footer.text or ""))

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
check(
    "commands load",
    {"дело", "обвинить", "setup_quest", "допросить", "досье"} <= names,
    str(sorted(names)),
)

for cmd_name in ("допросить", "досье"):
    cmd_obj = bot.tree.get_command(cmd_name)
    param = next((p for p in cmd_obj.parameters if p.name == "suspect"), None)
    check(f"{cmd_name} choices", param is not None and len(param.choices or []) == 6)
    check(f"{cmd_name} required", param is not None and param.required is True)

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
