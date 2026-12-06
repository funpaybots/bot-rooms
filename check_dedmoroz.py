# -*- coding: utf-8 -*-
"""Проверка детектива «Дед Мороз пропал» без Discord-подключения."""

import asyncio
import datetime
import io
import json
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

storage.DATA_DIR = os.path.join(tempfile.mkdtemp(prefix="rooms_dm_"), "data")

import dedmoroz_core as c
from cogs import dedmoroz as d

fails = []


def check(name, cond, extra=""):
    print(("OK   " if cond else "FAIL ") + name + (f"  {extra}" if extra else ""))
    if not cond:
        fails.append(name)


def at(day, hour, minute=0):
    return datetime.datetime(2026, 12, day, hour, minute, tzinfo=c.MSK)


S = d.STORY
check("story loaded", S is not None)
if S is None:
    print("\nВсего провалов: 1")
    sys.exit(1)

PRIVATE_PATH = os.path.join(BASE, "data", "dedmoroz_story.json")
SEALED_PATH = os.path.join(BASE, "assets", "dedmoroz_story.dat")
KEY_PATH = os.path.join(BASE, "data", "dedmoroz.key")
COG_SRC = open(os.path.join(BASE, "cogs", "dedmoroz.py"), encoding="utf-8").read()


def clue_moment(count):
    if count <= 0:
        return at(6, 18, 0)
    return c.parse_dt(S["evidence"][count - 1]["at"])


# ── Сюжет и защита от спойлеров ─────────────────────────────────────────────

keys = [s["key"] for s in S["suspects"]]
check("ten suspects", len(S["suspects"]) == 10, str(len(S["suspects"])))
check("unique suspect keys", len(set(keys)) == 10)
check("six evidence", len(S["evidence"]) == 6, str(len(S["evidence"])))
check("evidence indexed", [e["index"] for e in S["evidence"]] == list(range(1, 7)))
check("scenes present", len(S["scenes"]) >= 5, str(len(S["scenes"])))
check("questions present", len(S["questions"]) >= 10, str(len(S["questions"])))
check("four reasons", len(S["reasons"]) == 4)
check("ten alibi statements", len(S["alibis"]) == 10)
check("alibi keys unique", len({a["key"] for a in S["alibis"]}) == 10)
check(
    "alibi mix",
    sum(1 for a in S["alibis"] if a["lie"]) == 6
    and sum(1 for a in S["alibis"] if not a["lie"]) == 4,
)
check("culprit in suspects", S["truth"]["culprit"] in keys)
check("truth reason in reasons", S["truth"]["reason"] in {r["key"] for r in S["reasons"]})
check("confession non-empty", bool(S["truth"]["confession"].strip()))
check("epilogue non-empty", bool(S["truth"]["epilogue"].strip()))
check(
    "interrogation themes for all",
    all(
        all(s["interrogation"].get(t, "").strip() for t in ("alibi", "secret", "detail", "contradiction"))
        for s in S["suspects"]
    ),
)
check(
    "hearings for all",
    all((s.get("hear") or "").strip() for s in S["suspects"]),
)
check(
    "evidence reactions valid",
    all(e.get("reaction", {}).get("key") in keys for e in S["evidence"]),
)
check(
    "evidence links valid",
    all(key in keys for e in S["evidence"] for key in e.get("links", [])),
)
check(
    "board entries",
    all(e.get("board") for e in S["evidence"]),
)
check(
    "questions answers inside",
    all(0 <= q["answer"] < len(q["options"]) for q in S["questions"]),
)
check(
    "questions unique",
    len({q["question"] for q in S["questions"]}) == len(S["questions"]),
)

# Публичный код не должен знать ответа.
culprit_key = S["truth"]["culprit"]
culprit_name = c.suspect_map(S)[culprit_key]["name"]
check("no culprit key in cog", culprit_key not in COG_SRC.lower())
check("no culprit name in cog", culprit_name not in COG_SRC)
check("no CULPRIT constant", "CULPRIT" not in COG_SRC)
check("no confession in cog", S["truth"]["confession"][:40] not in COG_SRC)

# Сюжет вне публичного git: plain лежит в data/, а data/ в .gitignore.
gitignore = open(os.path.join(BASE, ".gitignore"), encoding="utf-8").read()
check("data ignored", "data/" in gitignore)
check("plain story local", os.path.exists(PRIVATE_PATH))
check("sealed story exists", os.path.exists(SEALED_PATH))

if os.path.exists(KEY_PATH) and os.path.exists(SEALED_PATH):
    sealed = c.load_sealed()
    check("sealed matches plain", sealed["truth"]["culprit"] == S["truth"]["culprit"])
    check("sealed has all suspects", len(sealed["suspects"]) == 10)
    raw = open(SEALED_PATH, encoding="utf-8").read()
    check("sealed hides culprit key", culprit_key not in raw)
    check("sealed hides confession", S["truth"]["confession"][:30] not in raw)
    wrong = c.seal_payload(b"x", "other-key")
    try:
        c.decrypt_payload(wrong, "not-the-key")
        ok = False
    except c.StoryError:
        ok = True
    check("sealed rejects wrong key", ok)
else:
    check("local key exists", False, "нет data/dedmoroz.key — прогони tools/seal_story.py")

# ── Фазы ─────────────────────────────────────────────────────────────────────

check("phase before", c.phase(S, at(6, 18, 59)) == "before")
check("phase case open", c.phase(S, at(6, 19, 0)) == "evidence")
check("phase first clue night", c.phase(S, at(6, 23, 0)) == "evidence")
check("phase vote open", c.phase(S, at(16, 19, 0)) == "vote")
check("phase vote late", c.phase(S, at(31, 20, 59)) == "vote")
check("phase results", c.phase(S, at(31, 21, 0)) == "results")
check("phase next year", c.phase(S, datetime.datetime(2027, 1, 1, tzinfo=c.MSK)) == "results")

check("opened none", len(c.opened_evidence(S, at(6, 19, 0))) == 0)
check("opened one", len(c.opened_evidence(S, at(6, 22, 20))) == 1)
check("opened all", len(c.opened_evidence(S, at(16, 19, 0))) == 6)
check("next evidence", c.next_evidence(S, at(6, 19, 0))["index"] == 1)
check("no next evidence", c.next_evidence(S, at(17, 0, 0)) is None)

check("vote closed early", c.voting_open(S, at(15, 23, 59)) is False)
check("vote open", c.voting_open(S, at(16, 19, 0)) is True)
check("vote closed at results", c.voting_open(S, at(31, 21, 0)) is False)

# ── Досье и допросы ─────────────────────────────────────────────────────────

check("dossier 0 clue", c.dossier_fields(S, at(6, 19, 0)) == ["who"])
check("dossier 2 clues", c.dossier_fields(S, clue_moment(2)) == ["who", "motive"])
check("dossier 3 clues", c.dossier_fields(S, clue_moment(3)) == ["who", "motive", "alibi"])
check("dossier 5 clues", c.dossier_fields(S, clue_moment(5)) == ["who", "motive", "alibi", "quote"])
check("dossier locked at start", len(c.dossier_locked(S, at(6, 19, 0))) == 3)

check("themes at start", c.interrogation_allowed(S, [], at(6, 19, 0)) == ["alibi"])
check("themes at 2", c.interrogation_allowed(S, [], clue_moment(2)) == ["alibi", "secret"])
check("themes at 4", c.interrogation_allowed(S, [], clue_moment(4)) == ["alibi", "secret", "detail"])
check(
    "contradiction needs all themes",
    c.interrogation_allowed(S, ["alibi", "secret"], clue_moment(6)) == ["alibi", "secret", "detail"],
)
check(
    "contradiction opens",
    c.interrogation_allowed(S, ["alibi", "secret", "detail"], clue_moment(6))
    == ["alibi", "secret", "detail", "contradiction"],
)
check("locked reasons", len(c.interrogation_locked(S, [], at(6, 19, 0))) == 3)

# ── Очки ─────────────────────────────────────────────────────────────────────

cfg = c.ensure_cfg({})
check("award dossier", c.award_dossier(cfg, 1, culprit_key) is True)
check("award dossier once", c.award_dossier(cfg, 1, culprit_key) is False)
check("dossier points", c.progress(cfg, 1)["points"] == 1)

delta1 = c.record_interrogation(cfg, 2, culprit_key, "alibi")
check("interrogation first", delta1 == 2, str(delta1))
delta2 = c.record_interrogation(cfg, 2, culprit_key, "secret")
check("interrogation second", delta2 == 0, str(delta2))
delta3 = c.record_interrogation(cfg, 2, culprit_key, "detail")
check("interrogation third bonus", delta3 == 2, str(delta3))
check("interrogation total", c.progress(cfg, 2)["points"] == 4)
check("repeat theme no points", c.record_interrogation(cfg, 2, culprit_key, "alibi") == 0)

check("daily new", c.record_daily_answer(cfg, 3, 7, 1) is True)
check("daily once", c.record_daily_answer(cfg, 3, 7, 0) is False)
q7 = next(q for q in S["questions"] if q["day"] == 7)
c.record_daily_answer(cfg, 4, 7, (q7["answer"] + 1) % len(q7["options"]))
stats = c.award_daily(cfg, 7, S)
check("daily award count", len(stats) == 2, str(stats))
check("daily correct 2", c.progress(cfg, 3)["points"] == 2, str(c.progress(cfg, 3)["points"]))
check("daily wrong 1", c.progress(cfg, 4)["points"] == 1, str(c.progress(cfg, 4)["points"]))
check("daily award once", c.award_daily(cfg, 7, S) == [])

lies = [a["key"] for a in S["alibis"] if a["lie"]]
correct, total_lies, marked = c.alibi_score(S, lies)
check("alibi full score", (correct, total_lies, marked) == (6, 6, 6), str((correct, total_lies, marked)))
correct2, _total, _m = c.alibi_score(S, lies[:3] + ["shubin", "kisel", "ploshkin"])
check("alibi partial score", correct2 == 3, str(correct2))

acfg = c.ensure_cfg({})
ok, msg = c.accuse(acfg, 5, culprit_key, S["truth"]["reason"], S, at(15, 23, 59))
check("accuse closed refused", ok is False)
ok, msg = c.accuse(acfg, 5, culprit_key, S["truth"]["reason"], S, at(17, 12, 0))
check("accuse accepted", ok is True, msg)
check("accuse stored", acfg["accused"]["5"]["suspect"] == culprit_key)
ok, msg = c.accuse(acfg, 5, "zoya", "fund", S, at(18, 12, 0))
check("accuse twice refused", ok is False)
check("accuse keeps first", acfg["accused"]["5"]["reason"] == S["truth"]["reason"])
ok, _ = c.accuse(acfg, 6, "zoya", "fund", S, at(18, 12, 0))
check("other accuse ok", ok is True)
ok, _ = c.accuse(acfg, 7, "nobody", "fund", S, at(18, 12, 0))
check("unknown suspect refused", ok is False)
ok, _ = c.accuse(acfg, 8, culprit_key, "nope", S, at(18, 12, 0))
check("unknown reason refused", ok is False)
check("winners", c.winners(acfg, S) == ["5"], str(c.winners(acfg, S)))

check("accuse points wrong", c.accuse_points(S, "zoya", "fund") == 0)
check(
    "accuse points right",
    c.accuse_points(S, culprit_key, S["truth"]["reason"]) == 15,
)
check("accuse points suspect only", c.accuse_points(S, culprit_key, "fund") == 10)

scfg = c.ensure_cfg({})
scfg["progress"]["10"] = {"points": 0, "dossier": [], "interrogation": {}, "daily": {}, "daily_awarded": []}
c.submit_alibi(scfg, 10, lies)
scfg["progress"]["10"]["points"] = 0
c.score_all(S, scfg)
check("alibi points", c.progress(scfg, 10)["points"] == 6, str(c.progress(scfg, 10)["points"]))
before = c.progress(scfg, 10)["points"]
c.score_all(S, scfg)
check("score idempotent", c.progress(scfg, 10)["points"] == before)

check("alibi submit once", c.submit_alibi(scfg, 10, []) is False)

check("top empty", c.top(c.ensure_cfg({}), 3) == [])
tcfg = c.ensure_cfg({})
c.add_points(tcfg, 1, 5)
c.add_points(tcfg, 2, 9)
c.add_points(tcfg, 3, 9)
names = [uid for uid, _ in c.top(tcfg, 3)]
check("top sorted", names == ["2", "3", "1"], str(names))

# ── Эмбеды ───────────────────────────────────────────────────────────────────

case_before = d.build_case_embed(at(6, 18, 0))
check("case before", "не открыто" in case_before.description.lower())
case_mid = d.build_case_embed(clue_moment(3))
check("case mid counter", "3/6" in case_mid.title, case_mid.title)
check("case question", any(f.name == "Вопрос" for f in case_mid.fields))
check("case suspects", any(f.name == "Десять подозреваемых" for f in case_mid.fields))

hub = d.build_hub_embed(clue_moment(2))
check("hub title", S["title"] in hub.title)
check("hub counter", any(f.name == "Улики" and f.value == "2 / 6" for f in hub.fields))
howto = d.build_howto_embed()
check("howto title", "Как играть" in howto.title)
check("howto gates", "после 2-й улики" in howto.description)

dos = d.build_dossier_embed(culprit_key, clue_moment(2))
check("dossier title", c.suspect_map(S)[culprit_key]["name"] in dos.title)
check("dossier motive", any(f.name == "Что скрывает" and f.value and "🔒" not in f.value for f in dos.fields))
check("dossier locked", any("🔒" in f.value for f in dos.fields))

dos_full = d.build_dossier_embed(culprit_key, clue_moment(5))
check("dossier full no locks", all("🔒" not in f.value for f in dos_full.fields))
check("dossier full quote", any(f.name == "Говорит" for f in dos_full.fields))

line = c.suspect_map(S)[culprit_key]["interrogation"]["secret"]
inter = d.build_interrogation_embed(culprit_key, "secret", line)
check("interrogation title", "Допрос" in inter.title)
check("interrogation text", line in inter.description)

ev = d.build_evidence_embed(S["evidence"][0])
check("evidence counter", "Улика 1/6" in ev.title)
check("evidence reaction", any(f.name == "Реакция" for f in ev.fields))
ev_last = d.build_evidence_embed(S["evidence"][-1])
check("evidence last opens vote", "обвинение открыто" in (ev_last.footer.text or ""))

sc = d.build_scene_embed(S["scenes"][0])
check("scene title", sc.title == S["scenes"][0]["title"])
check("scene text", sc.description == S["scenes"][0]["text"])

q = S["questions"][0]
qe = d.build_question_embed(q)
check("question options", all(opt in qe.description for opt in q["options"]))
recap = d.build_recap_embed(q, [(q["answer"], True), ((q["answer"] + 1) % 3, False)])
check("recap answer", q["options"][q["answer"]] in recap.description)
check("recap counts", "Ответили" in "".join(f.name for f in recap.fields))

al = d.build_alibi_embed()
check("alibi ten lines", all(f"**{i}.**" in al.description for i in range(1, 11)))
acc = d.build_accuse_embed()
check("accuse all suspects", all(s["name"] in acc.description for s in S["suspects"]))
check("accuse all reasons", all(r["text"] in acc.description for r in S["reasons"]))

prof = d.build_profile_embed(cfg, type("U", (), {"id": 3, "display_name": "Маша"})())
check("profile title", "Маша" in prof.title)
check("profile points", any(f.name == "Очки" for f in prof.fields))

board = d.build_board_embed(clue_moment(1))
check("board title", "Доска детектива" in board.title)
check("board timeline", any("21:55" in f.value for f in board.fields if f.name == "Хронология"))
board_empty = d.build_board_embed(at(6, 19, 0))
check("board empty", any("Пока пусто" in f.value for f in board_empty.fields))

# ── Кнопки ───────────────────────────────────────────────────────────────────

import discord

hub_view = d.HubView(None)
buttons = [c for c in hub_view.children if isinstance(c, discord.ui.Button)]
selects = [c for c in hub_view.children if isinstance(c, discord.ui.Select)]
check("hub five buttons", len(buttons) == 5, str(len(buttons)))
check("hub two selects", len(selects) == 2, str(len(selects)))
check(
    "hub labels",
    {b.label for b in buttons} == {"Дело", "Доска", "Обвинить", "Алиби", "Как играть"},
    str([b.label for b in buttons]),
)
check("hub unique ids", len({b.custom_id for b in hub_view.children}) == 7)

acc_view = d.AccuseView(None)
check("accuse two selects", len([c for c in acc_view.children if isinstance(c, discord.ui.Select)]) == 2)
check("accuse select ten", len(acc_view.suspect_select.options) == 10)
check("accuse reasons four", len(acc_view.reason_select.options) == 4)

daily_view = d.DailyView(None, 7, q)
check("daily three buttons", len(daily_view.children) == 3)
check(
    "daily ids",
    all(b.custom_id.startswith("dm_daily:7:") for b in daily_view.children),
)

alibi_view = d.AlibiView(None)
check("alibi ten toggles", len([c for c in alibi_view.children if isinstance(c, d.AlibiToggle)]) == 10)
alibi_view.toggle(2)
check("alibi toggle on", 2 in alibi_view.marked)
alibi_view.toggle(2)
check("alibi toggle off", 2 not in alibi_view.marked)
alibi_view.toggle(3)
check("alibi marked keys", alibi_view.marked_keys() == [S["alibis"][2]["key"]])

# ── Загрузка кога и команды ──────────────────────────────────────────────────

async def load_cog():
    from discord.ext import commands

    bot = commands.Bot(command_prefix="!", intents=discord.Intents.default())
    await bot.load_extension("cogs.dedmoroz")
    return bot


bot = asyncio.run(load_cog())
names = {cmd.name for cmd in bot.tree.get_commands()}
check(
    "commands load",
    {
        "дело",
        "досье",
        "допросить",
        "алиби",
        "обвинить",
        "профиль",
        "топ",
        "детектив",
        "стук",
        "setup_dedmoroz",
    }
    <= names,
    str(sorted(names)),
)
check("cog loaded", bot.get_cog("DedMoroz") is not None)
check(
    "persistent hub view",
    any(type(v).__name__ == "HubView" for v in bot.persistent_views),
)

# ── Кодировка ────────────────────────────────────────────────────────────────

src = COG_SRC + "\n" + open(os.path.join(BASE, "dedmoroz_core.py"), encoding="utf-8").read()
cjk = len(re.findall(r"[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7af]", src))
check("no CJK", cjk == 0, str(cjk))
check("cyrillic ok", "Дед Мороз" in src)

print(f"\nВсего провалов: {len(fails)}")
if fails:
    print("Провалились: " + ", ".join(fails))
    sys.exit(1)

