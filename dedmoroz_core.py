# -*- coding: utf-8 -*-
"""Логика дела «Дед Мороз пропал» без Discord.

Сюжет хранится зашифрованным в assets/dedmoroz_story.dat. Ключ — в переменной
окружения DEDMOROZ_KEY (на хосте) или в data/dedmoroz.key (локально, вне git).
Публичная репа видит только шифр и механику, но не ответ.

Здесь нет ни discord, ни storage — только чистые функции над словарями,
поэтому всё проверяется в check_dedmoroz.py.
"""

from __future__ import annotations

import base64
import datetime
import hashlib
import hmac
import json
import os

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

PLAIN_PATH = os.path.join(BASE_DIR, "data", "dedmoroz_story.json")
SEALED_PATH = os.path.join(BASE_DIR, "assets", "dedmoroz_story.dat")
KEY_PATH = os.path.join(BASE_DIR, "data", "dedmoroz.key")

KEY_ENV = "DEDMOROZ_KEY"

MSK = datetime.timezone(datetime.timedelta(hours=3))

DOSSIER_ORDER = ("who", "motive", "alibi", "quote")
DOSSIER_CLUES = {"who": 0, "motive": 2, "alibi": 3, "quote": 5}

THEME_ORDER = ("alibi", "secret", "detail", "contradiction")
THEME_CLUES = {"alibi": 0, "secret": 2, "detail": 4, "contradiction": 6}
THEME_LABELS = {
    "alibi": "алиби",
    "secret": "секрет",
    "detail": "деталь",
    "contradiction": "противоречие",
}

ROLE_DETECTIVE = "detective"
ROLE_BEST = "best"
ROLE_STUK = "stuk"


class StoryError(Exception):
    """Сюжет не найден, повреждён или ключ не подошёл."""


# ── Время ────────────────────────────────────────────────────────────────────


def now() -> datetime.datetime:
    return datetime.datetime.now(MSK)


def parse_dt(text: str) -> datetime.datetime:
    return datetime.datetime.fromisoformat(text).replace(tzinfo=MSK)


def fmt_dt(value: datetime.datetime) -> str:
    return value.strftime("%d.%m в %H:%M")


def fmt_day(value: datetime.datetime) -> str:
    return value.strftime("%d.%m")


# ── Сюжет ────────────────────────────────────────────────────────────────────


def _key_from_env_or_file() -> str:
    key = (os.environ.get(KEY_ENV) or "").strip()
    if key:
        return key
    if os.path.exists(KEY_PATH):
        with open(KEY_PATH, encoding="utf-8") as f:
            return f.read().strip()
    return ""


def seal_payload(raw: bytes, key: str) -> dict:
    """Шифруем байты: SHA-256-keystream + HMAC. Симметрично decrypt_payload."""
    if not key:
        raise StoryError("пустой ключ")
    nonce = os.urandom(16)
    kb = key.encode("utf-8")
    out = bytearray(len(raw))
    for offset in range(0, len(raw), 32):
        block = hashlib.sha256(kb + nonce + offset.to_bytes(8, "big")).digest()
        chunk = raw[offset : offset + 32]
        for index, byte in enumerate(chunk):
            out[offset + index] = byte ^ block[index]
    mac = hmac.new(kb, nonce + bytes(out), hashlib.sha256).hexdigest()
    return {
        "v": 1,
        "nonce": nonce.hex(),
        "mac": mac,
        "data": base64.b64encode(bytes(out)).decode("ascii"),
    }


def decrypt_payload(blob: dict, key: str) -> bytes:
    if not key:
        raise StoryError("ключ не задан")
    try:
        nonce = bytes.fromhex(str(blob["nonce"]))
        data = base64.b64decode(str(blob["data"]))
        mac = str(blob["mac"])
    except (KeyError, ValueError) as exc:
        raise StoryError("повреждённый файл сюжета") from exc
    kb = key.encode("utf-8")
    expected = hmac.new(kb, nonce + data, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, mac):
        raise StoryError("ключ не подходит к сюжету")
    out = bytearray(len(data))
    for offset in range(0, len(data), 32):
        block = hashlib.sha256(kb + nonce + offset.to_bytes(8, "big")).digest()
        chunk = data[offset : offset + 32]
        for index, byte in enumerate(chunk):
            out[offset + index] = byte ^ block[index]
    return bytes(out)


def load_plain(path: str | None = None) -> dict:
    path = path or PLAIN_PATH
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError) as exc:
        raise StoryError(f"не прочитан сюжет: {exc}") from exc


def load_sealed(path: str | None = None, key: str | None = None) -> dict:
    path = path or SEALED_PATH
    key = key if key is not None else _key_from_env_or_file()
    try:
        with open(path, encoding="utf-8") as f:
            blob = json.load(f)
    except (OSError, json.JSONDecodeError) as exc:
        raise StoryError(f"не прочитан зашифрованный сюжет: {exc}") from exc
    raw = decrypt_payload(blob, key)
    try:
        return json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise StoryError("сюжет расшифрован, но не разобран") from exc


def load_story() -> dict:
    """Локально можно держать открытый JSON, на хосте — только шифр."""
    if os.path.exists(PLAIN_PATH):
        story = load_plain()
    else:
        story = load_sealed()
    _validate(story)
    return story


def _validate(story: dict) -> None:
    for field in ("title", "suspects", "evidence", "scenes", "questions", "reasons", "truth"):
        if field not in story:
            raise StoryError(f"в сюжете нет поля {field}")
    keys = [s["key"] for s in story["suspects"]]
    if len(keys) != len(set(keys)):
        raise StoryError("ключи подозреваемых повторяются")
    for suspect in story["suspects"]:
        for field in ("name", "emoji", "role", "who", "motive", "alibi", "quote", "interrogation"):
            if field not in suspect:
                raise StoryError(f"у {suspect.get('key')} нет поля {field}")
        for theme in ("alibi", "secret", "detail", "contradiction"):
            if theme not in suspect["interrogation"]:
                raise StoryError(f"у {suspect['key']} нет темы {theme}")
    truth = story["truth"]
    if truth.get("culprit") not in keys:
        raise StoryError("виновный не из списка подозреваемых")
    reasons = {r["key"] for r in story["reasons"]}
    if truth.get("reason") not in reasons:
        raise StoryError("причина виновного не из списка причин")


# ── Расписание и фазы ────────────────────────────────────────────────────────


def suspect_map(story: dict) -> dict:
    return {s["key"]: s for s in story["suspects"]}


def reason_map(story: dict) -> dict:
    return {r["key"]: r for r in story["reasons"]}


def case_open_at(story: dict) -> datetime.datetime:
    return parse_dt(story["schedule"]["case_open"])


def vote_open_at(story: dict) -> datetime.datetime:
    return parse_dt(story["schedule"]["vote_open"])


def hearing_at(story: dict) -> datetime.datetime:
    return parse_dt(story["schedule"]["hearing"])


def results_at(story: dict) -> datetime.datetime:
    return parse_dt(story["schedule"]["results"])


def evidence_at(story: dict, item: dict) -> datetime.datetime:
    return parse_dt(item["at"])


def phase(story: dict, moment: datetime.datetime | None = None) -> str:
    moment = moment or now()
    if moment < case_open_at(story):
        return "before"
    if moment < vote_open_at(story):
        return "evidence"
    if moment < results_at(story):
        return "vote"
    return "results"


def opened_evidence(story: dict, moment: datetime.datetime | None = None) -> list:
    moment = moment or now()
    return [item for item in story["evidence"] if evidence_at(story, item) <= moment]


def clue_count(story: dict, moment: datetime.datetime | None = None) -> int:
    return len(opened_evidence(story, moment))


def next_evidence(story: dict, moment: datetime.datetime | None = None):
    moment = moment or now()
    for item in story["evidence"]:
        if evidence_at(story, item) > moment:
            return item
    return None


def voting_open(story: dict, moment: datetime.datetime | None = None) -> bool:
    moment = moment or now()
    return vote_open_at(story) <= moment < results_at(story)


# ── Досье и допросы ──────────────────────────────────────────────────────────


def dossier_fields(story: dict, moment: datetime.datetime | None = None) -> list:
    count = clue_count(story, moment)
    return [field for field in DOSSIER_ORDER if count >= DOSSIER_CLUES[field]]


def dossier_locked(story: dict, moment: datetime.datetime | None = None) -> list:
    """[(поле, номер улики, дата)] — что ещё закрыто и когда откроется."""
    count = clue_count(story, moment)
    result = []
    for field in DOSSIER_ORDER:
        need = DOSSIER_CLUES[field]
        if count < need:
            item = story["evidence"][need - 1]
            result.append((field, need, parse_dt(item["at"])))
    return result


def interrogation_allowed(
    story: dict, asked: list, moment: datetime.datetime | None = None
) -> list:
    count = clue_count(story, moment)
    allowed = []
    for theme in THEME_ORDER:
        if theme == "contradiction":
            if count >= 6 and set(asked) >= {"alibi", "secret", "detail"}:
                allowed.append(theme)
            continue
        if count >= THEME_CLUES[theme]:
            allowed.append(theme)
    return allowed


def interrogation_locked(
    story: dict, asked: list, moment: datetime.datetime | None = None
) -> list:
    """[(тема, причина)] — почему тема ещё недоступна."""
    allowed = set(interrogation_allowed(story, asked, moment))
    result = []
    for theme in THEME_ORDER:
        if theme in allowed:
            continue
        if theme == "contradiction":
            if not set(asked) >= {"alibi", "secret", "detail"}:
                result.append((theme, "сначала спроси алиби, секрет и деталь"))
            else:
                result.append((theme, "после последней улики"))
            continue
        need = THEME_CLUES[theme]
        item = story["evidence"][need - 1]
        result.append((theme, f"после улики {need} · {fmt_dt(parse_dt(item['at']))}"))
    return result


# ── Прогресс, очки ───────────────────────────────────────────────────────────


def ensure_cfg(cfg: dict) -> dict:
    cfg.setdefault("posted", {})
    cfg["posted"].setdefault("evidence", [])
    cfg["posted"].setdefault("scenes", [])
    cfg["posted"].setdefault("questions", [])
    cfg["posted"].setdefault("recap", [])
    cfg.setdefault("progress", {})
    cfg.setdefault("accused", {})
    cfg.setdefault("alibi", {})
    cfg.setdefault("stuk", {"first": None, "count": 0})
    cfg.setdefault("scored", False)
    return cfg


def progress(cfg: dict, user_id) -> dict:
    row = cfg.setdefault("progress", {}).setdefault(str(user_id), {})
    row.setdefault("points", 0)
    row.setdefault("dossier", [])
    row.setdefault("interrogation", {})
    row.setdefault("daily", {})
    row.setdefault("daily_awarded", [])
    return row


def add_points(cfg: dict, user_id, delta: int) -> int:
    row = progress(cfg, user_id)
    row["points"] = int(row.get("points") or 0) + int(delta)
    return row["points"]


def award_dossier(cfg: dict, user_id, key: str) -> bool:
    row = progress(cfg, user_id)
    if key in row["dossier"]:
        return False
    row["dossier"].append(key)
    add_points(cfg, user_id, 1)
    return True


def record_interrogation(cfg: dict, user_id, key: str, theme: str) -> int:
    """Сколько очков начислили: 2 за нового подозреваемого, 2 за три темы."""
    row = progress(cfg, user_id)
    entry = row["interrogation"].setdefault(key, {"themes": [], "bonus": False})
    delta = 0
    if theme not in entry["themes"]:
        entry["themes"].append(theme)
        if len(entry["themes"]) == 1:
            delta += 2
    if not entry["bonus"] and {"alibi", "secret", "detail"} <= set(entry["themes"]):
        entry["bonus"] = True
        delta += 2
    if delta:
        add_points(cfg, user_id, delta)
    return delta


def record_daily_answer(cfg: dict, user_id, day: int, choice: int) -> bool:
    row = progress(cfg, user_id)
    key = str(int(day))
    if key in row["daily"]:
        return False
    row["daily"][key] = int(choice)
    return True


def award_daily(cfg: dict, day: int, story: dict) -> list:
    """Начислить очки за ответы прошлого дня. Возвращает (uid, choice, верно)."""
    key = str(int(day))
    row_q = next((q for q in story["questions"] if int(q["day"]) == int(day)), None)
    if row_q is None:
        return []
    correct = int(row_q["answer"])
    result = []
    for uid, row in cfg.get("progress", {}).items():
        if key not in row.get("daily", {}):
            continue
        if day in row.get("daily_awarded", []):
            continue
        choice = int(row["daily"][key])
        ok = choice == correct
        add_points(cfg, uid, 2 if ok else 1)
        row.setdefault("daily_awarded", []).append(int(day))
        result.append((uid, choice, ok))
    return result


def submit_alibi(cfg: dict, user_id, marked: list) -> bool:
    uid = str(user_id)
    if uid in cfg.setdefault("alibi", {}):
        return False
    cfg["alibi"][uid] = sorted({str(key) for key in marked})
    return True


def alibi_score(story: dict, marked: list) -> tuple:
    """(верных отметок, всего ложных, всего отмечено)."""
    lies = {row["key"] for row in story["alibis"] if row.get("lie")}
    marked = set(marked or [])
    return len(marked & lies), len(lies), len(marked)


# ── Обвинение и итоги ────────────────────────────────────────────────────────


def accuse(
    cfg: dict,
    user_id,
    suspect: str,
    reason: str,
    story: dict,
    moment: datetime.datetime | None = None,
) -> tuple:
    if suspect not in suspect_map(story):
        return False, "Такого подозреваемого нет."
    if reason not in reason_map(story):
        return False, "Такой причины нет."
    if not voting_open(story, moment):
        return False, "Обвинение сейчас закрыто."
    uid = str(user_id)
    if uid in cfg.setdefault("accused", {}):
        prev = cfg["accused"][uid]
        name = suspect_map(story).get(prev.get("suspect"), {}).get("name", "кто-то")
        return False, f"Ты уже обвинял: {name}. Изменить нельзя."
    cfg["accused"][uid] = {
        "suspect": suspect,
        "reason": reason,
        "at": (moment or now()).isoformat(),
    }
    return True, "Обвинение принято. Разгадка — только в финале, 31 декабря."


def accuse_points(story: dict, suspect: str, reason: str) -> int:
    truth = story["truth"]
    points = 0
    if suspect == truth["culprit"]:
        points += 10
    if reason == truth["reason"]:
        points += 5
    return points


def winners(cfg: dict, story: dict) -> list:
    truth = story["truth"]
    result = []
    for uid, row in (cfg.get("accused") or {}).items():
        if row.get("suspect") == truth["culprit"] and row.get("reason") == truth["reason"]:
            result.append(uid)
    return result


def score_all(story: dict, cfg: dict) -> dict:
    """Досчитать очки за алиби и обвинения один раз. Возвращает статистику."""
    if cfg.get("scored"):
        return {"alibi": {}, "accused": {}}
    stats = {"alibi": {}, "accused": {}}
    for uid, marked in (cfg.get("alibi") or {}).items():
        correct, total_lies, total_marked = alibi_score(story, marked)
        add_points(cfg, uid, correct)
        stats["alibi"][uid] = (correct, total_lies, total_marked)
    for uid, row in (cfg.get("accused") or {}).items():
        delta = accuse_points(story, row.get("suspect"), row.get("reason"))
        add_points(cfg, uid, delta)
        stats["accused"][uid] = delta
    cfg["scored"] = True
    return stats


def top(cfg: dict, limit: int = 3) -> list:
    rows = [(uid, int(row.get("points") or 0)) for uid, row in (cfg.get("progress") or {}).items()]
    rows = [row for row in rows if row[1] > 0]
    rows.sort(key=lambda row: (-row[1], row[0]))
    return rows[:limit]


def stuk_mark(cfg: dict, user_id, story: dict) -> tuple:
    """Первый постучавший получает роль. Возвращает (статус, номер)."""
    state = cfg.setdefault("stuk", {"first": None, "count": 0})
    uid = str(user_id)
    if state.get("first") is None:
        state["first"] = uid
    state["count"] = int(state.get("count") or 0) + 1
    if state["first"] == uid and state["count"] == 1:
        return "first", 1
    return "again", state["count"]
