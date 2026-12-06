# -*- coding: utf-8 -*-
"""Квест «Кто украл подарки»: улики, заседание, обвинение и итоги.

Расписание (МСК, декабрь):
  13, 15, 17, 19, 21, 23, 25, 27 — по одной улике в 19:00;
  14, 16, 18, 20, 22, 24, 26 — короткие сцены дела в 19:00;
  28 в 17:00 — тайный свидетель, в 18:00 — заседание;
  28 в 19:00 — открывается обвинение (кнопки и /обвинить);
  31 в 21:00 — итоги, роль детективам и диплом в ЛС.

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

EVIDENCE_DAYS = (13, 15, 17, 19, 21, 23, 25, 27)
EVIDENCE_HOUR = 19
SCENE_DAYS = (14, 16, 18, 20, 22, 24, 26)
HEARING_DAY = 28
HEARING_HOUR = 18
VOTE_HOUR = 19
RESULTS_DAY = 31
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
    "Гном вспомнил: в день кражи Эльф просил у него запасной ключ — «на "
    "минутку, гирлянду проверить». Ключ он вернул, но не тот, что взял.",
    "В журнале кладовой стёрта запись за тот вечер. На странице остался "
    "отпечаток маленькой ладони — слишком маленький для взрослого.",
    "Олень наконец признался: ночью он вёз мешок в приют. Кто просил — не "
    "говорит. «Я не спрашиваю, я вожу».",
    "В приюте нашли подарки. Дети говорят: приходил «маленький помощник» и "
    "сказал, что это от всех. Одной коробки не хватает — той, что без имени, "
    "с подписью «тому, кого забыли».",
)

EVIDENCE_CAPTIONS = (
    "Маленькие следы у кладовой",
    "Обрывок зелёной ткани с блёстками",
    "Ключ, который вернулся сам",
    "Мешок вынесли через заднюю дверь",
    "Эльф просил запасной ключ",
    "Стёртая запись и маленькая ладонь",
    "Ночной рейс Оленя в приют",
    "Подарки нашлись, одной не хватает",
)

SCENES = {
    14: (
        "🌨️ Слух",
        "Снегурочка вспоминает: в вечер кражи кто-то маленький шмыгнул за угол "
        "кладовой. Она решила, что показалось, и никому не сказала.",
    ),
    16: (
        "🔑 Ключ гуляет",
        "Гном второй день нервничает: ключ лежит не там, где он его оставил. "
        "«Я уже сам себе не верю», — говорит он и проверяет замок по десять раз.",
    ),
    18: (
        "🛷 Ночная дорога",
        "Кто-то видел сани Оленя на дороге к приюту. Олень молчит и смотрит в "
        "сторону. На прямой вопрос отвечает: «Я вожу, а не болтаю».",
    ),
    20: (
        "🧝 Слишком рвётся помогать",
        "Эльф сам вызвался помогать следствию: предлагает версии, бегает с "
        "вопросами и всё время уточняет, что уже известно. Чуть слишком сильно.",
    ),
    22: (
        "✉️ Записка под дверью",
        "Под дверью нашли записку: «Не ищите. Подарки там, где нужнее». Почерк "
        "неровный, будто писали в спешке и левой рукой.",
    ),
    24: (
        "👀 Ночью у кладовой",
        "Снеговик видел, как кто-то маленький пытался положить ключ обратно в "
        "карман Гному. Силуэт был в зелёном. Снеговик снова не поднял тревогу.",
    ),
    26: (
        "📝 Черновик списка",
        "Снегурочка нашла в снегу черновик списка подарков. Два имени дописаны "
        "сверху другим почерком. Дед Мороз говорит, что не писал их.",
    ),
}

# Реакция подозреваемого на улику: день -> (ключ, реплика).
EVIDENCE_REACTIONS = {
    13: ("snowman", "Маленькие, частые... Я же говорил — показалось. Теперь уже не кажется."),
    15: ("elf", "Это не моя ткань. У меня... другая. Наверное."),
    17: ("gnome", "Вернулся сам. В карман. Я даже не заметил, когда."),
    19: ("snowman", "Я думал, помощник. Они все помощники, если не поднимать тревогу."),
    21: ("elf", "Я же сказал — гирлянда! Она мигала."),
    23: ("gnome", "Я не стирал. У меня и резинки нет."),
    25: ("deer", "Я вожу. Мне не платят за вопросы."),
    27: ("snowmaiden", "Значит, не вор. Значит, кто-то просто не спросил."),
}

# Кто с кем связан на доске детектива: день улики -> подозреваемые.
SUSPECT_LINKS = {
    13: ("elf", "snowman"),
    15: ("elf",),
    17: ("gnome", "elf"),
    19: ("snowman", "deer"),
    21: ("gnome", "elf"),
    23: ("elf", "gnome"),
    25: ("deer",),
    27: ("elf", "deer"),
}

ROLE_SHORT = {
    "santa": "дарит подарки",
    "snowmaiden": "снежинки и настроение",
    "gnome": "кладовщик",
    "snowman": "сторож",
    "deer": "транспорт",
    "elf": "стажёр",
}

SUSPECT_COLORS = {
    "santa": (168, 72, 72),
    "snowmaiden": (96, 132, 196),
    "gnome": (138, 104, 62),
    "snowman": (150, 164, 190),
    "deer": (156, 112, 70),
    "elf": (86, 148, 104),
}

BOARD_LABELS = {
    13: "следы",
    15: "зелёная ткань",
    17: "ключ вернулся",
    19: "мешок",
    21: "запасной ключ",
    23: "журнал",
    25: "сани",
    27: "приют",
}

# Вопрос дня: день -> (вопрос, варианты, индекс ответа, разбор).
DAILY_QUESTIONS = {
    13: (
        "Чьи следы остались у кладовой?",
        ("Деда Мороза", "Эльфа-стажёра", "Оленя"),
        1,
        "Маленькие и частые — кто-то шёл на цыпочках.",
    ),
    14: (
        "Кто, по словам Снегурочки, шмыгнул за угол?",
        ("Гном", "кто-то маленький", "Снеговик"),
        1,
        "Она решила, что показалось, и никому не сказала.",
    ),
    15: (
        "Что осталось на полке в кладовой?",
        ("зелёная ткань с блёстками", "синяя шуба", "морковка"),
        0,
        "Зелёный костюм только у Эльфа.",
    ),
    16: (
        "Что Гном делает по десять раз за вечер?",
        ("пересчитывает мешки", "проверяет замок", "пишет жалобы"),
        1,
        "Ключ лежит не там, где он его оставил.",
    ),
    17: (
        "Где Гном нашёл пропавший ключ?",
        ("в снегу", "в своём кармане", "в сарае"),
        1,
        "Он клянётся, что не понимает, как ключ там оказался.",
    ),
    18: (
        "Чьи сани видели на дороге к приюту?",
        ("Оленя", "Гнома", "Деда Мороза"),
        0,
        "Олень отвечает: «Я вожу, а не болтаю».",
    ),
    19: (
        "Почему Снеговик не поднял тревогу?",
        ("испугался", "решил, что это помощник", "заснул"),
        1,
        "Он принял маленького за помощника Деда Мороза.",
    ),
    20: (
        "Кто сам вызвался помогать следствию?",
        ("Снегурочка", "Эльф-стажёр", "Олень"),
        1,
        "Предлагает версии, бегает с вопросами — чуть слишком сильно.",
    ),
    21: (
        "Зачем Эльф просил запасной ключ?",
        ("закрыть кладовую", "проверить гирлянду", "починить сани"),
        1,
        "«На минутку, гирлянду проверить».",
    ),
    22: (
        "Что было в записке под дверью?",
        ("«Не ищите»", "«Простите»", "«Спасибо»"),
        0,
        "«Не ищите. Подарки там, где нужнее».",
    ),
    23: (
        "Что осталось на стёртой странице журнала?",
        ("отпечаток ладони", "капля воска", "след сапога"),
        0,
        "Маленькая ладонь — слишком маленькая для взрослого.",
    ),
    24: (
        "Какого цвета был силуэт у кладовой ночью?",
        ("синего", "зелёного", "серого"),
        1,
        "Снеговик снова не поднял тревогу.",
    ),
    25: (
        "Куда Олень вёз мешок?",
        ("на площадь", "в приют", "в гараж"),
        1,
        "Он признался, но кто просил — не сказал.",
    ),
    26: (
        "Чей почерк в черновике списка?",
        ("Деда Мороза", "не Деда Мороза", "Снегурочки"),
        1,
        "Дед Мороз говорит, что не писал эти имена.",
    ),
    27: (
        "Какой коробки не хватает?",
        ("с бантом", "той, что без имени", "самой большой"),
        1,
        "Подпись: «тому, кого забыли».",
    ),
}

DAILY_DAYS = tuple(sorted(DAILY_QUESTIONS))
DAILY_HOUR = 19
DAILY_MINUTE = 30
POLL_LETTERS = ("A", "B", "C", "D")


INTERROGATIONS = {
    "santa": (
        "Подарки? Я их выдаю, а не ворую. Это, если хочешь знать, моя работа.",
        "В ночь пропажи я был на площади — репетировал речь. Снегурочка "
        "подтвердит, она стояла рядом.",
        "Если кто и шарил в кладовой, так это не я. У меня борода, я в дверь "
        "тихо не пролезу.",
    ),
    "snowmaiden": (
        "Я весь вечер раздавала снежинки у ёлки. Меня видели десятки людей.",
        "В кладовую я не заходила. Мне туда незачем — я за настроение отвечаю, "
        "а не за мешки.",
        "Хотя... я видела, как кто-то маленький шмыгнул за угол. Думала, "
        "показалось. Теперь уже не уверена.",
    ),
    "gnome": (
        "Ключ пропал днём. Я искал его весь вечер, а потом нашёл в кармане. "
        "Сам не понимаю, как он туда попал.",
        "Кто мог подбросить? Да кто угодно. У меня карман большой, я его "
        "никогда не застёгиваю.",
        "Я не хотел говорить... но эльф крутился рядом, когда я открывал "
        "кладовую. Очень крутился. Я ещё подумал — чего ему надо?",
    ),
    "snowman": (
        "Я стоял на посту. Ночь была тихая, только снег скрипел под ногами.",
        "Морковка пропала. Это не улика, конечно, но обидно. Я к ней привык.",
        "Следы были маленькие. Я подумал — показалось. Теперь жалею, что не "
        "позвал никого.",
    ),
    "deer": (
        "Я вёз сани. Ночью. Это всё, что тебе нужно знать.",
        "Куда вёз? Не твоё дело. Меня попросили — я сделал. Я не спрашиваю, "
        "я вожу.",
        "Ладно. В приют. Но кто просил — не скажу. Не хочу подставлять. "
        "Сам догадайся.",
    ),
    "elf": (
        "Я не брал! Я вообще... я чинил гирлянду. Всю ночь. Она мигала.",
        "Ключ? Мне его подбросили. Честно! Я даже не знаю, от чего он. "
        "Может, это ключ от чего-то другого.",
        "Хорошо. Я хотел помочь. В списках не было двоих детей. Я не вор. "
        "Я просто... не знал, как попросить.",
    ),
}

DOSSIERS = {
    "santa": {
        "who": "Главный по подаркам. Триста лет стажа, ни одного прогула.",
        "motive": "Никакого. Подарки — его работа, а не добыча.",
        "alibi": "Площадь, репетиция речи. Подтверждает Снегурочка.",
        "quote": "«Я их выдаю, а не ворую»",
    },
    "snowmaiden": {
        "who": "Правая рука Деда Мороза. Отвечает за снежинки и настроение.",
        "motive": "Нет. Ей хватает своей доли славы.",
        "alibi": "Ёлка на площади, раздача снежинок.",
        "quote": "«Меня видели десятки людей»",
    },
    "gnome": {
        "who": "Кладовщик. Знает, где что лежит, и молчит об этом.",
        "motive": "Мешок ему не нужен — у него ключи от всех мешков.",
        "alibi": "Кладовая, но ключ пропадал днём.",
        "quote": "«Ключ вернулся сам. В карман»",
    },
    "snowman": {
        "who": "Сторож. Стоит на посту круглосуточно, но тает от внимания.",
        "motive": "Нет. Он физически не мог унести мешок.",
        "alibi": "Пост у задней двери. Всё видел, но не поднял тревогу.",
        "quote": "«Следы были маленькие»",
    },
    "deer": {
        "who": "Транспорт. Возит сани и молчит.",
        "motive": "Просили — вёз. Мотив не его, а того, кто просил.",
        "alibi": "Ночной рейс. Куда — не говорит.",
        "quote": "«Меня попросили»",
    },
    "elf": {
        "who": "Стажёр. Чинит гирлянды и путается в показаниях.",
        "motive": "Хотел помочь тем, кого забыли. Или что-то скрывает.",
        "alibi": "Гирлянда. Никто не подтверждает.",
        "quote": "«Ключ мне подбросили!»",
    },
}

SECRET_NOTE = (
    "Я видел, как эльф выходил из кладовой с мешком. Он плакал и повторял: "
    "«их же забыли». Не выдавай меня — я и так боюсь."
)

EPILOGUE = (
    "Через неделю в приюте был настоящий праздник. Эльф-стажёр не потерял "
    "работу — Дед Мороз сделал его помощником по забытым спискам. Двоих "
    "детей вписали первыми. Подарки дошли до всех."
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
    "Я взял ключ, пока Гном отвернулся, и унёс мешок. Одну коробку оставил "
    "себе — ту, что без имени. Отнёс её мальчику, которого не вписали ни в "
    "один список. Если это воровство — я готов вернуть. Только не забирайте "
    "у детей."
)

VERDICT_GOOD = (
    "Дело раскрыто: подарки унесли не ради наживы, а чтобы никто не остался "
    "без праздника. Эльф-стажёр признался и вернул ключ. Дед Мороз лично "
    "дописал двоих детей в список, а коробку без имени вручили самому младшему."
)


def _now() -> datetime.datetime:
    return datetime.datetime.now(MSK)


def _dt(day: int, hour: int) -> datetime.datetime:
    return datetime.datetime(QUEST_YEAR, 12, day, hour, 0, tzinfo=MSK)


def _dtm(day: int, hour: int, minute: int) -> datetime.datetime:
    return datetime.datetime(QUEST_YEAR, 12, day, hour, minute, tzinfo=MSK)


def daily_due(now: datetime.datetime | None = None) -> list:
    """Дни вопросов, время которых уже наступило."""
    now = now or _now()
    return [
        day
        for day in DAILY_DAYS
        if now >= _dtm(day, DAILY_HOUR, DAILY_MINUTE)
    ]


def phase(now: datetime.datetime | None = None) -> str:
    """Стадия квеста: before / evidence / hearing / vote / results."""
    now = now or _now()
    if now < _dt(EVIDENCE_DAYS[0], EVIDENCE_HOUR):
        return "before"
    if now < _dt(HEARING_DAY, HEARING_HOUR):
        return "evidence"
    if now < _dt(HEARING_DAY, VOTE_HOUR):
        return "hearing"
    if now < _dt(RESULTS_DAY, RESULTS_HOUR):
        return "vote"
    return "results"


def opened_evidence(now: datetime.datetime | None = None) -> list:
    """Дни, чьи улики уже опубликованы по времени."""
    now = now or _now()
    return [day for day in EVIDENCE_DAYS if now >= _dt(day, EVIDENCE_HOUR)]


def voting_open(now: datetime.datetime | None = None) -> bool:
    now = now or _now()
    return _dt(HEARING_DAY, VOTE_HOUR) <= now < _dt(RESULTS_DAY, RESULTS_HOUR)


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
    cfg["posted"].setdefault("scenes", [])
    cfg.setdefault("accused", {})
    return cfg


def _mark_active(cfg: dict, user_id: int):
    """Запомнить, кто участвует в расследовании — из них выберем свидетеля."""
    active = cfg.setdefault("active", [])
    uid = str(user_id)
    if uid not in active:
        active.append(uid)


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
    reaction = EVIDENCE_REACTIONS.get(day)
    if reaction:
        key, line = reaction
        name, emoji = SUSPECT_BY_KEY[key]
        embed.add_field(
            name="Реакция",
            value=f"**{emoji} {name}:** *{line}*",
            inline=False,
        )
    return embed


def build_scene_embed(day: int) -> discord.Embed:
    title, text = SCENES[day]
    embed = discord.Embed(title=title, color=SNOW, description=text)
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
        value=f"{_fmt_dt(RESULTS_DAY, RESULTS_HOUR)}",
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
        status = f"Обвинение открыто — `/обвинить` до {_fmt_dt(RESULTS_DAY, RESULTS_HOUR)}"
    elif stage == "results":
        status = "Дело закрыто"
    elif stage == "hearing":
        status = "Идёт заседание"
    else:
        status = "Собираем улики"
    embed.add_field(name="Статус", value=status, inline=True)
    embed.set_footer(text=f"сборка {BUILD} · /допросить · /досье")
    return embed


def build_hub_embed(now: datetime.datetime | None = None) -> discord.Embed:
    """Хаб: одно сообщение с кнопками вместо запоминания команд."""
    now = now or _now()
    opened = opened_evidence(now)
    stage = phase(now)
    if stage == "vote":
        status = "Обвинение открыто — выбирай версию"
    elif stage == "results":
        status = "Дело закрыто"
    elif stage == "hearing":
        status = "Идёт заседание"
    elif stage == "before":
        status = "Дело ещё не открыто"
    else:
        status = "Собираем улики"

    embed = discord.Embed(
        title="🕵️ Дело о пропавших подарках",
        color=COLOR,
        description=(
            "Восемь улик, шесть подозреваемых и один вор.\n\n"
            "Кнопки ниже — то же самое, что команды:\n"
            "📁 досье · 🔎 допрос · 🧵 доска · ⚖️ обвинение\n\n"
            "Смотри улики, читай показания и держи версию до 31-го."
        ),
    )
    embed.add_field(
        name="Улики",
        value=f"{len(opened)} / {len(EVIDENCE_DAYS)} открыто",
        inline=True,
    )
    embed.add_field(name="Статус", value=status, inline=True)
    embed.add_field(
        name="Расписание",
        value=(
            f"Улики и сцены: {_fmt_dt(EVIDENCE_DAYS[0], EVIDENCE_HOUR)} — "
            f"{_fmt_dt(max(EVIDENCE_DAYS[-1], SCENE_DAYS[-1]), EVIDENCE_HOUR)}\n"
            f"Вопрос дня: каждый день в {DAILY_HOUR}:{DAILY_MINUTE:02d}\n"
            f"Заседание: {_fmt_dt(HEARING_DAY, HEARING_HOUR)}\n"
            f"Обвинение: до {_fmt_dt(RESULTS_DAY, RESULTS_HOUR)}\n"
            f"Итоги: {_fmt_dt(RESULTS_DAY, RESULTS_HOUR)}"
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
            "**1.** Улики выходят через день в 19:00 — картинка, текст и реакция "
            "кого-то из подозреваемых.\n"
            "**2.** Между уликами — короткие сцены и вопрос дня в 19:30.\n"
            "**3.** Допрос и досье помогают поймать кого-то на противоречиях.\n"
            "**4.** 28 декабря — заседание, затем обвинение до 31-го, 21:00.\n"
            "**5.** Голос один и не меняется. Угадал — роль детектива и диплом.\n\n"
            "Всё то же самое есть в командах: `/дело`, `/досье`, `/допросить`, "
            "`/обвинить`."
        ),
    )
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


def next_line(cfg: dict, user_id: int, key: str) -> tuple:
    """Следующая реплика допроса: (текст, сколько показано, всё ли выжато)."""
    lines = INTERROGATIONS.get(key)
    if not lines:
        return None, 0, True
    rows = cfg.setdefault("interrogations", {}).setdefault(str(user_id), {})
    shown = int(rows.get(key) or 0)
    if shown >= len(lines):
        return None, shown, True
    rows[key] = shown + 1
    return lines[shown], shown + 1, False


def build_interrogation_embed(key: str, text: str, shown: int) -> discord.Embed:
    name, emoji = SUSPECT_BY_KEY[key]
    embed = discord.Embed(
        title=f"🔎 Допрос · {emoji} {name}",
        color=COLOR,
        description=f"*{text}*",
    )
    embed.set_footer(
        text=f"Показание {shown}/{len(INTERROGATIONS[key])} · сборка {BUILD}"
    )
    return embed


def build_dossier_embed(key: str) -> discord.Embed:
    name, emoji = SUSPECT_BY_KEY[key]
    row = DOSSIERS[key]
    embed = discord.Embed(
        title=f"📁 Досье · {emoji} {name}",
        color=COLOR,
        description=row["who"],
    )
    embed.add_field(name="Мотив", value=row["motive"], inline=False)
    embed.add_field(name="Алиби", value=row["alibi"], inline=False)
    embed.add_field(name="Говорит", value=row["quote"], inline=False)
    embed.set_footer(text=f"сборка {BUILD}")
    return embed


def build_secret_embed() -> discord.Embed:
    embed = discord.Embed(
        title="🤫 Тайный свидетель",
        color=GOLD,
        description=SECRET_NOTE,
    )
    embed.add_field(
        name="Что делать",
        value=(
            "Решай сам: рассказать в канале или придержать. "
            "Бот не скажет, кому досталась записка."
        ),
        inline=False,
    )
    embed.set_footer(text="Это сообщение только для тебя")
    return embed


def build_epilogue_embed() -> discord.Embed:
    return discord.Embed(
        title="🎁 Эпилог",
        color=GOLD,
        description=EPILOGUE,
    )


def build_evidence_poll(day: int) -> discord.Poll:
    index = EVIDENCE_DAYS.index(day) + 1
    poll = discord.Poll(
        question=f"Кто главный подозреваемый? · улика {index}",
        duration=datetime.timedelta(hours=24),
    )
    for _, name, emoji in SUSPECTS:
        poll.add_answer(text=name, emoji=emoji)
    return poll


def build_daily_poll(day: int) -> discord.Poll:
    """Вопрос дня нативной опросом — люди голосуют, ответ в разборе завтра."""
    question, options, _answer, _why = DAILY_QUESTIONS[day]
    poll = discord.Poll(
        question=f"Вопрос дня · {day} декабря: {question}",
        duration=datetime.timedelta(hours=24),
    )
    for index, option in enumerate(options):
        poll.add_answer(text=f"{POLL_LETTERS[index]}. {option}")
    return poll


def build_daily_recap_embed(day: int) -> discord.Embed:
    question, options, answer, why = DAILY_QUESTIONS[day]
    return discord.Embed(
        title=f"💡 Вчерашний вопрос · {day} декабря",
        color=SNOW,
        description=(
            f"**{question}**\n"
            f"Правильный ответ: **{POLL_LETTERS[answer]}. {options[answer]}**\n"
            f"{why}"
        ),
    )


def choose_secret(active, exclude=()):
    """Случайный кандидат на тайного свидетеля или None."""
    pool = [uid for uid in (active or []) if uid not in set(exclude)]
    return random.choice(pool) if pool else None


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


def _shorten(text: str, font, max_width: float) -> str:
    """Обрезаем подпись по ширине с многоточием."""
    if font.getlength(text) <= max_width:
        return text
    while text and font.getlength(text + "…") > max_width:
        text = text[:-1]
    return text + "…"


def make_diploma(name: str, date_text: str = "31 декабря 2026") -> io.BytesIO:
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


def _icon_footprints(draw, box):
    x0, y0, x1, y1 = box
    for index in range(7):
        t = index / 6
        cx = x0 + (x1 - x0) * t
        cy = y1 - (y1 - y0) * t * 0.82
        r = 15 - index * 0.9
        draw.ellipse(
            [cx - r, cy - r * 1.45, cx + r, cy + r * 1.45],
            fill=(214, 228, 248),
        )
        for toe in (-1, 0, 1):
            tx = cx + toe * r * 0.62
            ty = cy - r * 1.75
            draw.ellipse(
                [tx - r * 0.26, ty - r * 0.26, tx + r * 0.26, ty + r * 0.26],
                fill=(214, 228, 248),
            )


def _icon_cloth(draw, box):
    x0, y0, x1, y1 = box
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    points = [
        (cx - 135, cy - 35),
        (cx - 95, cy - 85),
        (cx - 45, cy - 60),
        (cx - 5, cy - 100),
        (cx + 45, cy - 70),
        (cx + 95, cy - 95),
        (cx + 135, cy - 45),
        (cx + 105, cy + 5),
        (cx + 140, cy + 50),
        (cx + 95, cy + 80),
        (cx + 55, cy + 65),
        (cx + 20, cy + 105),
        (cx - 25, cy + 80),
        (cx - 70, cy + 100),
        (cx - 105, cy + 60),
        (cx - 130, cy + 15),
    ]
    draw.polygon(points, fill=(46, 118, 88), outline=(28, 80, 58))
    # бахрома по нижнему краю
    for offset in range(-80, 90, 22):
        draw.line(
            [(cx + offset, cy + 78), (cx + offset + 4, cy + 104)],
            fill=(38, 100, 74),
            width=3,
        )
    rnd = random.Random(7)
    for _ in range(30):
        px = rnd.uniform(cx - 100, cx + 100)
        py = rnd.uniform(cy - 70, cy + 80)
        r = rnd.uniform(1.5, 3.5)
        draw.ellipse([px - r, py - r, px + r, py + r], fill=(236, 226, 150))


def _icon_key(draw, box):
    x0, y0, x1, y1 = box
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    draw.ellipse(
        [cx - 70, cy - 110, cx + 70, cy + 30],
        outline=(212, 175, 55),
        width=16,
    )
    draw.ellipse([cx - 34, cy - 74, cx + 34, cy - 6], fill=(16, 24, 46))
    draw.rectangle([cx - 12, cy + 20, cx + 12, cy + 150], fill=(212, 175, 55))
    draw.rectangle([cx + 12, cy + 100, cx + 78, cy + 122], fill=(212, 175, 55))
    draw.rectangle([cx + 12, cy + 138, cx + 58, cy + 160], fill=(212, 175, 55))


def _icon_sack(draw, box):
    x0, y0, x1, y1 = box
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    # торчащие углы ткани
    draw.polygon(
        [(cx - 52, cy - 118), (cx - 88, cy - 150), (cx - 38, cy - 134)],
        fill=(96, 64, 40),
    )
    draw.polygon(
        [(cx + 52, cy - 118), (cx + 88, cy - 150), (cx + 38, cy - 134)],
        fill=(96, 64, 40),
    )
    # тело и шея
    draw.ellipse([cx - 128, cy - 58, cx + 128, cy + 140], fill=(122, 82, 52))
    draw.polygon(
        [(cx - 58, cy - 52), (cx - 46, cy - 122), (cx + 46, cy - 122), (cx + 58, cy - 52)],
        fill=(108, 72, 46),
    )
    # верёвка и узел
    draw.line([(cx - 62, cy - 112), (cx + 62, cy - 112)], fill=(212, 175, 55), width=9)
    draw.ellipse([cx - 14, cy - 130, cx + 14, cy - 102], fill=(212, 175, 55))
    draw.line([(cx, cy - 102), (cx - 18, cy - 74)], fill=(212, 175, 55), width=5)
    draw.line([(cx, cy - 102), (cx + 18, cy - 74)], fill=(212, 175, 55), width=5)
    rnd = random.Random(3)
    for _ in range(9):
        px = rnd.uniform(cx - 95, cx + 95)
        py = rnd.uniform(cy - 30, cy + 105)
        r = rnd.uniform(4, 7)
        draw.ellipse([px - r, py - r, px + r, py + r], fill=(240, 230, 190))


def _icon_shelter(draw, box):
    x0, y0, x1, y1 = box
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    draw.rectangle([cx - 115, cy - 40, cx + 115, cy + 120], fill=(96, 64, 46))
    draw.polygon(
        [(cx - 145, cy - 30), (cx, cy - 140), (cx + 145, cy - 30)],
        fill=(150, 62, 62),
    )
    draw.polygon(
        [(cx - 145, cy - 30), (cx - 110, cy - 52), (cx, cy - 150), (cx + 110, cy - 52), (cx + 145, cy - 30), (cx + 120, cy - 24), (cx, cy - 128), (cx - 120, cy - 24)],
        fill=(236, 244, 255),
    )
    draw.rectangle([cx - 32, cy + 35, cx + 32, cy + 120], fill=(64, 42, 30))
    draw.rectangle([cx - 95, cy - 5, cx - 45, cy + 40], fill=(240, 220, 140))
    draw.rectangle([cx + 45, cy - 5, cx + 95, cy + 40], fill=(240, 220, 140))
    draw.line([(cx - 70, cy - 5), (cx - 70, cy + 40)], fill=(96, 64, 46), width=3)
    draw.line([(cx + 70, cy - 5), (cx + 70, cy + 40)], fill=(96, 64, 46), width=3)


def _icon_spare_key(draw, box):
    x0, y0, x1, y1 = box
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    # большой ключ
    draw.ellipse([cx - 128, cy - 66, cx - 48, cy + 14], outline=(212, 175, 55), width=14)
    draw.ellipse([cx - 104, cy - 42, cx - 72, cy - 10], fill=(16, 24, 46))
    draw.rectangle([cx - 98, cy + 6, cx - 78, cy + 146], fill=(212, 175, 55))
    draw.rectangle([cx - 78, cy + 96, cx - 26, cy + 116], fill=(212, 175, 55))
    draw.rectangle([cx - 78, cy + 130, cx - 38, cy + 146], fill=(212, 175, 55))
    # маленький ключ
    draw.ellipse([cx + 36, cy - 52, cx + 88, cy], outline=(198, 208, 226), width=9)
    draw.ellipse([cx + 54, cy - 34, cx + 70, cy - 18], fill=(16, 24, 46))
    draw.rectangle([cx + 56, cy - 4, cx + 70, cy + 92], fill=(198, 208, 226))
    draw.rectangle([cx + 70, cy + 56, cx + 112, cy + 70], fill=(198, 208, 226))


def _icon_journal(draw, box):
    x0, y0, x1, y1 = box
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    # раскрытая книга
    draw.polygon(
        [(cx - 255, cy - 70), (cx - 20, cy - 105), (cx - 20, cy + 120), (cx - 255, cy + 92)],
        fill=(230, 235, 244),
        outline=(120, 132, 152),
    )
    draw.polygon(
        [(cx + 255, cy - 70), (cx + 20, cy - 105), (cx + 20, cy + 120), (cx + 255, cy + 92)],
        fill=(214, 222, 236),
        outline=(120, 132, 152),
    )
    draw.line([(cx - 8, cy - 108), (cx - 8, cy + 120)], fill=(120, 132, 152), width=3)
    # строки
    for i in range(6):
        y = cy - 60 + i * 26
        draw.line([(cx - 225, y), (cx - 50, y + 4)], fill=(140, 152, 172), width=4)
        draw.line([(cx + 50, y + 2), (cx + 225, y - 4)], fill=(140, 152, 172), width=4)
    # стёртая запись
    draw.rectangle([cx + 60, cy + 30, cx + 210, cy + 56], fill=(196, 204, 218))
    for i in range(5):
        draw.line(
            [(cx + 64, cy + 34 + i * 5), (cx + 206, cy + 50 + i * 5)],
            fill=(150, 160, 178),
            width=2,
        )
    # маленькая ладонь
    px, py = cx + 105, cy - 42
    draw.ellipse([px - 22, py - 16, px + 22, py + 26], fill=(46, 118, 88))
    for offset in (-16, -6, 4, 14):
        draw.ellipse([px + offset - 5, py - 34, px + offset + 5, py - 8], fill=(46, 118, 88))


def _icon_sleigh(draw, box):
    x0, y0, x1, y1 = box
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    # луна
    draw.ellipse([cx + 140, cy - 110, cx + 225, cy - 24], fill=(226, 234, 248))
    draw.ellipse([cx + 162, cy - 128, cx + 247, cy - 42], fill=(16, 24, 46))
    # полозья
    draw.line([(cx - 230, cy + 96), (cx + 120, cy + 96)], fill=(198, 208, 226), width=10)
    draw.arc([cx + 88, cy + 50, cx + 148, cy + 110], 270, 360, fill=(198, 208, 226), width=10)
    draw.line([(cx - 230, cy + 128), (cx + 120, cy + 128)], fill=(160, 172, 194), width=8)
    # корпус
    draw.polygon(
        [(cx - 220, cy + 20), (cx - 60, cy + 20), (cx - 40, cy + 92), (cx - 220, cy + 92)],
        fill=(150, 62, 62),
        outline=(112, 42, 42),
    )
    draw.line([(cx - 220, cy + 54), (cx - 50, cy + 54)], fill=(212, 175, 55), width=5)
    # мешок
    draw.ellipse([cx - 120, cy - 90, cx + 10, cy + 30], fill=(122, 82, 52))
    draw.polygon(
        [(cx - 62, cy - 84), (cx - 50, cy - 130), (cx - 8, cy - 130), (cx + 4, cy - 84)],
        fill=(108, 72, 46),
    )
    draw.line([(cx - 58, cy - 122), (cx + 2, cy - 122)], fill=(212, 175, 55), width=7)


EVIDENCE_ICONS = (
    _icon_footprints,
    _icon_cloth,
    _icon_key,
    _icon_sack,
    _icon_spare_key,
    _icon_journal,
    _icon_sleigh,
    _icon_shelter,
)


def make_evidence_image(day: int) -> io.BytesIO:
    """Иллюстрация к улике: тёмная открытка с иконкой и подписью."""
    from PIL import Image, ImageDraw, ImageFont

    index = EVIDENCE_DAYS.index(day) + 1
    width, height = 900, 520
    image = Image.new("RGB", (width, height), (10, 16, 34))
    draw = ImageDraw.Draw(image)

    for y in range(height):
        t = y / height
        draw.line(
            [(0, y), (width, y)],
            fill=(int(10 + 12 * t), int(16 + 20 * t), int(34 + 38 * t)),
        )

    draw.rectangle([16, 16, width - 16, height - 16], outline=(212, 175, 55), width=2)

    rnd = random.Random(90 + index)
    for _ in range(38):
        x = rnd.uniform(34, width - 34)
        y = rnd.uniform(34, height - 34)
        _snowflake(draw, x, y, rnd.uniform(2.0, 5.0), (58, 74, 110))

    title_font = ImageFont.truetype(FONT_BOLD, 40)
    small_font = ImageFont.truetype(FONT_REGULAR, 19)
    body_font = ImageFont.truetype(FONT_REGULAR, 23)

    _text_at(draw, width / 2, 62, f"УЛИКА {index}", title_font, (212, 175, 55))
    _text_at(
        draw,
        width / 2,
        100,
        f"дело о пропавших подарках · {_fmt_dt(day, EVIDENCE_HOUR)}",
        small_font,
        (170, 185, 210),
    )

    EVIDENCE_ICONS[index - 1](draw, (220, 140, 680, 390))

    _text_at(draw, width / 2, 466, EVIDENCE_CAPTIONS[index - 1], body_font, (232, 238, 250))

    buffer = io.BytesIO()
    image.save(buffer, "PNG", optimize=True)
    buffer.seek(0)
    return buffer


def _initials(name: str) -> str:
    parts = [p for p in re.split(r"[\s\-]+", name) if p]
    return "".join(p[0] for p in parts[:2]).upper()


def _rect_edge(cx, cy, hw, hh, tx, ty) -> tuple:
    """Точка на рамке карточки по направлению к цели — для нитей."""
    dx, dy = tx - cx, ty - cy
    if not dx and not dy:
        return (cx, cy)
    scale = min(
        hw / abs(dx) if dx else 1e9,
        hh / abs(dy) if dy else 1e9,
    )
    return (cx + dx * scale, cy + dy * scale)


def make_board_image(opened, guild_name: str = "Night Cat") -> io.BytesIO:
    """Доска детектива: подозреваемые в круге, улики по краю, красные нити."""
    from PIL import Image, ImageDraw, ImageFont

    opened = {day for day in (opened or ()) if day in EVIDENCE_DAYS}
    width, height = 1200, 900
    image = Image.new("RGB", (width, height), (9, 14, 30))
    draw = ImageDraw.Draw(image)

    for y in range(height):
        t = y / height
        draw.line(
            [(0, y), (width, y)],
            fill=(int(9 + 18 * t), int(14 + 23 * t), int(30 + 40 * t)),
        )

    draw.rectangle([14, 14, width - 14, height - 14], outline=(212, 175, 55), width=2)
    draw.rectangle([22, 22, width - 22, height - 22], outline=(90, 105, 145), width=1)

    rnd = random.Random(1225)
    for _ in range(52):
        x = rnd.uniform(30, width - 30)
        y = rnd.uniform(30, height - 30)
        r = rnd.uniform(2.0, 5.0)
        for angle in range(0, 360, 60):
            rad = math.radians(angle)
            draw.line(
                [(x, y), (x + math.cos(rad) * r, y + math.sin(rad) * r)],
                fill=(48, 62, 98),
                width=1,
            )

    title_font = ImageFont.truetype(FONT_BOLD, 28)
    sub_font = ImageFont.truetype(FONT_REGULAR, 15)
    name_font = ImageFont.truetype(FONT_BOLD, 15)
    role_font = ImageFont.truetype(FONT_REGULAR, 10)
    init_font = ImageFont.truetype(FONT_BOLD, 13)
    label_font = ImageFont.truetype(FONT_BOLD, 13)
    date_font = ImageFont.truetype(FONT_REGULAR, 13)
    tiny_font = ImageFont.truetype(FONT_REGULAR, 10)
    badge_font = ImageFont.truetype(FONT_BOLD, 13)
    foot_font = ImageFont.truetype(FONT_REGULAR, 12)

    cx0, cy0 = 600, 440
    sw, sh = 160, 100
    ew, eh = 150, 64

    # Подозреваемые — кольцом вокруг центра.
    spos = {}
    for (key, name, emoji), angle in zip(SUSPECTS, (-90, -30, 30, 90, 150, 210)):
        rad = math.radians(angle)
        cx = cx0 + 200 * math.cos(rad)
        cy = cy0 + 200 * math.sin(rad)
        spos[key] = (cx, cy)
        color = SUSPECT_COLORS[key]
        draw.rounded_rectangle(
            [cx - sw / 2, cy - sh / 2, cx + sw / 2, cy + sh / 2],
            radius=12,
            fill=(20, 28, 50),
            outline=color,
            width=2,
        )
        draw.ellipse(
            [cx - 16, cy - 46, cx + 16, cy - 14],
            fill=(26, 36, 62),
            outline=color,
            width=2,
        )
        draw.text((cx, cy - 30), _initials(name), font=init_font, fill=color, anchor="mm")
        draw.text(
            (cx, cy - 2),
            _shorten(name, name_font, sw - 12),
            font=name_font,
            fill=(232, 238, 250),
            anchor="mm",
        )
        draw.text(
            (cx, cy + 20),
            _shorten(ROLE_SHORT[key], role_font, sw - 12),
            font=role_font,
            fill=(132, 148, 182),
            anchor="mm",
        )

    # Улики — внешним кольцом, между подозреваемыми.
    epos = {}
    e_angles = (-67.5, -22.5, 22.5, 67.5, 112.5, 157.5, 202.5, 247.5)
    for index, (day, angle) in enumerate(zip(EVIDENCE_DAYS, e_angles), start=1):
        rad = math.radians(angle)
        ex = cx0 + 410 * math.cos(rad)
        ey = cy0 + 410 * math.sin(rad)
        epos[day] = (ex, ey)
        is_open = day in opened
        draw.rounded_rectangle(
            [ex - ew / 2, ey - eh / 2, ex + ew / 2, ey + eh / 2],
            radius=10,
            fill=(40, 34, 22) if is_open else (14, 20, 38),
            outline=(212, 175, 55) if is_open else (31, 42, 68),
            width=2 if is_open else 1,
        )
        draw.ellipse(
            [ex - 66, ey - 14, ex - 38, ey + 14],
            fill=(212, 175, 55) if is_open else (26, 36, 58),
            outline=(120, 104, 60) if is_open else (42, 54, 82),
            width=1,
        )
        draw.text(
            (ex - 52, ey),
            str(index),
            font=badge_font,
            fill=(20, 16, 8) if is_open else (120, 136, 170),
            anchor="mm",
        )
        draw.text(
            (ex - 30, ey - 12),
            BOARD_LABELS[day] if is_open else "закрыто",
            font=label_font,
            fill=(232, 226, 202) if is_open else (96, 110, 140),
            anchor="lm",
        )
        draw.text(
            (ex - 30, ey + 13),
            f"{day:02d}.12" if is_open else "ещё не открыта",
            font=date_font if is_open else tiny_font,
            fill=(168, 156, 124) if is_open else (74, 88, 116),
            anchor="lm",
        )

    # Нити: только по открытым уликам.
    for day in EVIDENCE_DAYS:
        if day not in opened:
            continue
        ax, ay = epos[day]
        for key in SUSPECT_LINKS[day]:
            bx, by = spos[key]
            start = _rect_edge(ax, ay, ew / 2, eh / 2, bx, by)
            end = _rect_edge(bx, by, sw / 2, sh / 2, ax, ay)
            draw.line([start, end], fill=(126, 56, 52), width=1)
            for px, py in (start, end):
                draw.ellipse([px - 3.5, py - 3.5, px + 3.5, py + 3.5], fill=(186, 76, 68))
                draw.ellipse([px - 1.3, py - 1.3, px + 1.3, py + 1.3], fill=(242, 212, 178))

    # Центр — заголовок и счётчик на отдельной плашке.
    draw.rounded_rectangle(
        [cx0 - 140, cy0 - 42, cx0 + 140, cy0 + 40],
        radius=14,
        fill=(11, 17, 34),
        outline=(58, 74, 110),
        width=1,
    )
    draw.text(
        (cx0, cy0 - 20),
        "ДОСКА ДЕТЕКТИВА",
        font=title_font,
        fill=(212, 175, 55),
        anchor="mm",
    )
    draw.text(
        (cx0, cy0 + 14),
        _shorten(
            f"{_safe_name(guild_name, 22)} · улик {len(opened)} / {len(EVIDENCE_DAYS)}",
            sub_font,
            300,
        ),
        font=sub_font,
        fill=(150, 168, 200),
        anchor="mm",
    )

    draw.text(
        (cx0, height - 30),
        f"сборка {BUILD} · нити появляются вместе с уликами",
        font=foot_font,
        fill=(110, 126, 158),
        anchor="mm",
    )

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


class HubButton(discord.ui.Button):
    def __init__(self, cog: "Quest", action: str, label: str, emoji: str, style):
        super().__init__(
            label=label,
            emoji=emoji,
            style=style,
            custom_id=f"quest_hub:{action}",
        )
        self.cog = cog
        self.action = action

    async def callback(self, interaction: discord.Interaction):
        if interaction.guild_id is None:
            await interaction.response.send_message(
                "Кнопки работают только на сервере.", ephemeral=True
            )
            return
        if self.action == "case":
            await interaction.response.send_message(
                embed=build_case_embed(), ephemeral=True
            )
        elif self.action == "howto":
            await interaction.response.send_message(
                embed=build_howto_embed(), ephemeral=True
            )
        elif self.action == "board":
            opened = opened_evidence()
            filename = "board.png"
            await interaction.response.send_message(
                file=discord.File(
                    make_board_image(opened, interaction.guild.name),
                    filename=filename,
                ),
                ephemeral=True,
            )
        elif self.action == "accuse":
            if not voting_open():
                await interaction.response.send_message(
                    f"Обвинение откроется {_fmt_dt(HEARING_DAY, VOTE_HOUR)}.",
                    ephemeral=True,
                )
                return
            await interaction.response.send_message(
                "Выбери, кого обвиняешь. Ответ один и не меняется.",
                view=AccuseView(self.cog, interaction.guild_id),
                ephemeral=True,
            )


class HubSelect(discord.ui.Select):
    def __init__(self, cog: "Quest", kind: str):
        self.cog = cog
        self.kind = kind
        options = [
            discord.SelectOption(
                label=name,
                value=key,
                emoji=emoji,
                description=ROLE_SHORT[key],
            )
            for key, name, emoji in SUSPECTS
        ]
        placeholder = (
            "Открыть досье…" if kind == "dossier" else "Допросить…"
        )
        super().__init__(
            placeholder=placeholder,
            min_values=1,
            max_values=1,
            options=options,
            custom_id=f"quest_hub:{kind}",
        )

    async def callback(self, interaction: discord.Interaction):
        if interaction.guild_id is None:
            await interaction.response.send_message(
                "Выбор работает только на сервере.", ephemeral=True
            )
            return
        key = self.values[0]
        if self.kind == "dossier":
            await interaction.response.send_message(
                embed=build_dossier_embed(key), ephemeral=True
            )
            return
        async with self.cog._lock:
            data = _all()
            cfg = _gcfg(data, interaction.guild_id)
            _mark_active(cfg, interaction.user.id)
            text, shown, done = next_line(cfg, interaction.user.id, key)
            save(QUEST_FILE, data)
        if text is None:
            name = SUSPECT_BY_KEY[key][0]
            await interaction.response.send_message(
                f"{name} больше ничего не скажет. Пока что.", ephemeral=True
            )
            return
        await interaction.response.send_message(
            embed=build_interrogation_embed(key, text, shown),
            ephemeral=True,
        )


class HubView(discord.ui.View):
    """Одно сообщение вместо запоминания команд. Живёт после перезапуска."""

    def __init__(self, cog: "Quest"):
        super().__init__(timeout=None)
        self.add_item(HubButton(cog, "case", "Дело", "🗂️", discord.ButtonStyle.primary))
        self.add_item(HubButton(cog, "board", "Доска", "🧵", discord.ButtonStyle.secondary))
        self.add_item(HubButton(cog, "accuse", "Обвинить", "⚖️", discord.ButtonStyle.danger))
        self.add_item(HubButton(cog, "howto", "Как играть", "❓", discord.ButtonStyle.secondary))
        self.add_item(HubSelect(cog, "dossier"))
        self.add_item(HubSelect(cog, "interrogate"))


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
        self.bot.add_view(HubView(self))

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
        async with self._lock:
            data = _all()
            cfg = _gcfg(data, interaction.guild_id)
            _mark_active(cfg, interaction.user.id)
            save(QUEST_FILE, data)
        await interaction.response.send_message(embed=build_case_embed(), ephemeral=True)

    @app_commands.command(name="допросить", description="Допросить подозреваемого 🔎")
    @app_commands.guild_only()
    @app_commands.describe(suspect="Кого допрашиваем")
    @app_commands.choices(
        suspect=[
            app_commands.Choice(name=f"{emoji} {name}", value=key)
            for key, name, emoji in SUSPECTS
        ]
    )
    @app_commands.checks.cooldown(1, 5.0, key=lambda i: (i.guild_id, i.user.id))
    async def interrogate(self, interaction: discord.Interaction, suspect: app_commands.Choice[str]):
        async with self._lock:
            data = _all()
            cfg = _gcfg(data, interaction.guild_id)
            _mark_active(cfg, interaction.user.id)
            text, shown, done = next_line(cfg, interaction.user.id, suspect.value)
            save(QUEST_FILE, data)
        if text is None:
            name = SUSPECT_BY_KEY[suspect.value][0]
            await interaction.response.send_message(
                f"{name} больше ничего не скажет. Пока что.", ephemeral=True
            )
            return
        await interaction.response.send_message(
            embed=build_interrogation_embed(suspect.value, text, shown),
            ephemeral=True,
        )

    @app_commands.command(name="досье", description="Профиль подозреваемого 📁")
    @app_commands.guild_only()
    @app_commands.describe(suspect="Чьё досье открыть")
    @app_commands.choices(
        suspect=[
            app_commands.Choice(name=f"{emoji} {name}", value=key)
            for key, name, emoji in SUSPECTS
        ]
    )
    @app_commands.checks.cooldown(1, 5.0, key=lambda i: (i.guild_id, i.user.id))
    async def dossier(self, interaction: discord.Interaction, suspect: app_commands.Choice[str]):
        async with self._lock:
            data = _all()
            cfg = _gcfg(data, interaction.guild_id)
            _mark_active(cfg, interaction.user.id)
            save(QUEST_FILE, data)
        await interaction.response.send_message(
            embed=build_dossier_embed(suspect.value), ephemeral=True
        )

    @app_commands.command(name="детектив", description="Хаб дела: доска, досье и обвинение 🧵")
    @app_commands.guild_only()
    @app_commands.checks.cooldown(1, 30.0, key=lambda i: (i.guild_id, i.user.id))
    async def hub_cmd(self, interaction: discord.Interaction):
        await interaction.response.send_message(
            embed=build_hub_embed(), view=HubView(self)
        )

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
            _mark_active(cfg, interaction.user.id)
            ok, message = accuse(cfg, interaction.user.id, key)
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
        if ch is not None and cfg.get("enabled") and not cfg["posted"].get("hub"):
            try:
                await ch.send(embed=build_hub_embed(), view=HubView(self))
                cfg["posted"]["hub"] = True
                save(QUEST_FILE, data)
            except discord.HTTPException:
                log.exception("Не смог опубликовать хаб квеста")
        state = "включён" if cfg.get("enabled") else "выключен"
        embed = discord.Embed(
            title="🕵️ Квест «Кто украл подарки»",
            color=COLOR,
            description=(
                f"Статус: **{state}**\n"
                f"Канал: {ch.mention if ch else '—'}\n\n"
                f"Улики: {_fmt_dt(EVIDENCE_DAYS[0], EVIDENCE_HOUR)} — "
                f"{_fmt_dt(EVIDENCE_DAYS[-1], EVIDENCE_HOUR)}\n"
                f"Сцены: {_fmt_dt(SCENE_DAYS[0], EVIDENCE_HOUR)} — "
                f"{_fmt_dt(SCENE_DAYS[-1], EVIDENCE_HOUR)}\n"
                f"Заседание: {_fmt_dt(HEARING_DAY, HEARING_HOUR)}\n"
                f"Обвинение: {_fmt_dt(HEARING_DAY, VOTE_HOUR)} — "
                f"{_fmt_dt(RESULTS_DAY, RESULTS_HOUR)}\n"
                f"Итоги: {_fmt_dt(RESULTS_DAY, RESULTS_HOUR)}"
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
                await self._publish_scenes(data, guild, cfg, channel, now)
                await self._publish_daily(data, guild, cfg, channel, now)
                await self._maybe_secret(data, guild, cfg, channel, now)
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
            filename = f"evidence_{day}.png"
            embed.set_image(url=f"attachment://{filename}")
            try:
                await channel.send(
                    embed=embed,
                    file=discord.File(make_evidence_image(day), filename=filename),
                )
            except discord.HTTPException:
                log.exception("Не смог опубликовать улику %s", day)
                continue
            try:
                await channel.send(poll=build_evidence_poll(day))
            except discord.HTTPException:
                log.exception("Не смог опубликовать опрос по улике %s", day)
            posted.append(day)
            save(QUEST_FILE, data)

    async def _publish_scenes(self, data, guild, cfg, channel, now):
        posted = cfg["posted"].setdefault("scenes", [])
        opened = [day for day in SCENE_DAYS if now >= _dt(day, EVIDENCE_HOUR)]
        late = len(opened) - len(posted) > 1
        for day in opened:
            if day in posted:
                continue
            embed = build_scene_embed(day)
            if late:
                embed.set_footer(text=f"Запоздалая запись · сборка {BUILD}")
            try:
                await channel.send(embed=embed)
            except discord.HTTPException:
                log.exception("Не смог опубликовать сцену %s", day)
                continue
            posted.append(day)
            save(QUEST_FILE, data)

    async def _publish_daily(self, data, guild, cfg, channel, now):
        """Вопрос дня в 19:30 и разбор вчерашнего перед новым."""
        posted = cfg["posted"].setdefault("daily", [])
        recapped = cfg["posted"].setdefault("daily_recap", [])
        fresh = [day for day in daily_due(now) if day not in posted]
        if not fresh:
            return
        fresh.sort()
        if len(fresh) > 1:
            # Старые вопросы задним числом не догоняем — иначе канал завалит.
            posted.extend(fresh[:-1])
            save(QUEST_FILE, data)
        target = fresh[-1]

        previous = target - 1
        if previous in posted and previous not in recapped:
            try:
                await channel.send(embed=build_daily_recap_embed(previous))
            except discord.HTTPException:
                log.exception("Не смог опубликовать разбор вопроса %s", previous)
            else:
                recapped.append(previous)
                save(QUEST_FILE, data)

        try:
            await channel.send(poll=build_daily_poll(target))
        except discord.HTTPException:
            log.exception("Не смог опубликовать вопрос дня %s", target)
            return
        posted.append(target)
        save(QUEST_FILE, data)

    async def _maybe_secret(self, data, guild, cfg, channel, now):
        """За час до заседания один активный участник получает тайную записку."""
        if now < _dt(HEARING_DAY, 17) or (cfg.get("secret") or {}).get("sent"):
            return
        cfg["secret"] = {"sent": True, "user_id": None}
        save(QUEST_FILE, data)

        active = list(cfg.get("active") or [])
        random.shuffle(active)
        for uid in active[:8]:
            member = guild.get_member(int(uid))
            if member is None or member.bot:
                continue
            try:
                await member.send(embed=build_secret_embed())
            except discord.HTTPException:
                continue
            cfg["secret"]["user_id"] = uid
            save(QUEST_FILE, data)
            return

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
        if now < _dt(RESULTS_DAY, RESULTS_HOUR) or cfg["posted"].get("results"):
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
            await channel.send(embed=build_epilogue_embed())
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
