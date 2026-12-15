# -*- coding: utf-8 -*-
"""Проверка V2 bot-rooms без Discord: доступы, лимиты, кик без мьюта."""

import asyncio
import os
import re
import sys
import tempfile
from types import SimpleNamespace

import discord

TMP = tempfile.mkdtemp(prefix="rooms_v2_")
sys.path.insert(0, r"C:\Users\tomoe\Downloads\bot-rooms")

import storage

storage.DATA_DIR = os.path.join(TMP, "data")

from cogs import rooms as rc

fails = []


def check(name, cond, extra=""):
    print(("OK   " if cond else "FAIL ") + name + (f"  {extra}" if extra else ""))
    if not cond:
        fails.append(name)


# ── Фейки ────────────────────────────────────────────────────────────────────

class FakePerms:
    def __init__(self, admin=False):
        self.administrator = admin


class FakeMember:
    def __init__(self, uid, name=None, bot=False, admin=False):
        self.id = uid
        self.display_name = name or f"user{uid}"
        self.bot = bot
        self.guild_permissions = FakePerms(admin)
        self.sent = []
        self.moved = []

    async def send(self, **kw):
        self.sent.append(kw)

    async def move_to(self, channel, **kw):
        self.moved.append((channel, kw))


class FakeGuild:
    def __init__(self, gid, members=()):
        self.id = gid
        self.members = {m.id: m for m in members}
        self.channels = {}

    def get_member(self, uid):
        return self.members.get(uid)

    def get_channel(self, cid):
        return self.channels.get(cid)


class FakeVC:
    def __init__(self, gid, cid, guild):
        self.id = cid
        self.guild = guild
        self.guild_id = gid
        self.mention = f"<#{cid}>"
        self.perms = {}

    async def set_permissions(self, target, **kw):
        self.perms[getattr(target, "id", target)] = kw


class FakeResponse:
    def __init__(self):
        self.sent = []
        self.edited = []

    async def send_message(self, *a, **kw):
        self.sent.append((a, kw))

    async def edit_message(self, **kw):
        self.edited.append(kw)


class FakeItx:
    def __init__(self, uid, values=(), guild=None):
        self.user = SimpleNamespace(id=uid)
        self.guild = guild
        self.data = {"values": list(values)}
        self.response = FakeResponse()


# ── Лимит уголков ────────────────────────────────────────────────────────────

check("default room limit", rc._room_limit(900) == 1)

cfg = rc._cfg(900)
cfg["room_limit_per_user"] = 3
rc._save_cfg(900, cfg)
check("configured room limit", rc._room_limit(900) == 3)

cfg["room_limit_per_user"] = "abc"
rc._save_cfg(900, cfg)
check("broken limit falls back", rc._room_limit(900) == 1)

cfg["room_limit_per_user"] = 0
rc._save_cfg(900, cfg)
check("zero limit clamps to 1", rc._room_limit(900) == 1)

# ── Владение комнатами ───────────────────────────────────────────────────────

rc._save_rooms(600, {
    "500": {"owner_id": 1, "partner_id": 2, "kind": "couple"},
    "501": {"owner_id": 3},
    "502": {"owner_id": 1},
})
owned = {ch for ch, _ in rc._owned_rooms(600, 1)}
check("owned rooms only by owner", owned == {"500", "502"}, str(sorted(owned)))
check("partner does not own", rc._owned_rooms(600, 2) == [])
check("stranger owns nothing", rc._owned_rooms(600, 99) == [])

# ── Списки доступа ───────────────────────────────────────────────────────────

check("access ids parse", rc._access_ids({"friends": ["3", 3, "x", None, "4"]}, "friends") == [3, 4])
check("access ids missing", rc._access_ids({}, "friends") == [])

rc._save_rooms(601, {"700": {"owner_id": 1, "partner_id": 2}})
check("set access add", rc._set_access(601, 700, "friends", 3, True) is True)
check("set access dedupe", rc._set_access(601, 700, "friends", 3, True) is True)
check("friend stored once", rc._access_ids(rc._rooms(601)["700"], "friends") == [3])
check("set access remove", rc._set_access(601, 700, "friends", 3, False) is True)
check("friend removed", rc._access_ids(rc._rooms(601)["700"], "friends") == [])
check("set access missing room", rc._set_access(601, 999, "friends", 3, True) is False)

for uid in range(100, 125):
    rc._set_access(601, 700, "viewers", uid, True)
check("access cap", rc._set_access(601, 700, "viewers", 125, True) is False)
check("access cap keeps 25", len(rc._access_ids(rc._rooms(601)["700"], "viewers")) == 25)

# ── Права владельца/партнёра/админа ──────────────────────────────────────────

guild = FakeGuild(601, [
    FakeMember(1, "owner"),
    FakeMember(2, "partner"),
    FakeMember(3, "friend"),
    FakeMember(9, "admin", admin=True),
])
vc = FakeVC(601, 700, guild)
guild.channels[700] = vc

owner_itx = FakeItx(1, guild=guild)
partner_itx = FakeItx(2, guild=guild)
stranger_itx = FakeItx(3, guild=guild)
admin_itx = FakeItx(9, guild=guild)
check("owner allowed", rc.RoomPanel._check_owner(owner_itx, vc) is True)
check("partner allowed", rc.RoomPanel._check_owner(partner_itx, vc) is True)
check("stranger denied", rc.RoomPanel._check_owner(stranger_itx, vc) is False)
check("admin allowed", rc.RoomPanel._check_owner(admin_itx, vc) is True)

# ── Панель: новая кнопка ─────────────────────────────────────────────────────

panel = rc.RoomPanel(700)
check("panel has 8 buttons", len(panel.children) == 8, str(len(panel.children)))
check("access custom id", panel.children[6].custom_id == "room_access_700")
check("access button label", "Доступ" in panel.children[6].label)
check("voice custom id", panel.children[7].custom_id == "room_voice_700")
check("voice button label", "Звук" in panel.children[7].label)

# ── Вьюха доступа: пустая и заполненная ──────────────────────────────────────

rc._save_rooms(601, {"700": {"owner_id": 1, "partner_id": 2}})
empty_view = rc.AccessView(vc)
check("empty access view has 2 pickers", len(empty_view.children) == 2, str(len(empty_view.children)))
check("empty access embed", "Пока никого" in empty_view.embed().description)

rc._save_rooms(601, {"700": {"owner_id": 1, "partner_id": 2, "friends": [3], "viewers": [4]}})
filled_view = rc.AccessView(vc)
check("filled access view has remove", len(filled_view.children) == 3, str(len(filled_view.children)))
labels = [o.label for o in filled_view.children[2].options]
check("friend marked in remove", any(l.startswith("👫") for l in labels), str(labels))
check("viewer marked in remove", any(l.startswith("👁") for l in labels), str(labels))
embed_text = filled_view.embed().description
check("embed lists friend", "<@3>" in embed_text)
check("embed lists viewer", "<@4>" in embed_text)

# ── Добавление друга ─────────────────────────────────────────────────────────

rc._save_rooms(601, {"700": {"owner_id": 1, "partner_id": 2}})
view = rc.AccessView(vc)
itx = FakeItx(1, values=["3"], guild=guild)
asyncio.run(view._grant(itx, "friend"))
check(
    "friend gets connect",
    vc.perms.get(3) == {"view_channel": True, "connect": True, "speak": True},
    str(vc.perms.get(3)),
)
check("friend saved", rc._access_ids(rc._rooms(601)["700"], "friends") == [3])
check("friend view edited", bool(itx.response.edited))

# ── Только видеть: понижение прав ───────────────────────────────────────────

view2 = rc.AccessView(vc)
itx2 = FakeItx(1, values=["3"], guild=guild)
asyncio.run(view2._grant(itx2, "viewer"))
check(
    "viewer cannot connect",
    vc.perms.get(3) == {"view_channel": True, "connect": False},
    str(vc.perms.get(3)),
)
info = rc._rooms(601)["700"]
check("viewer moved out of friends", rc._access_ids(info, "friends") == [])
check("viewer saved", rc._access_ids(info, "viewers") == [3])

# ── Обратное повышение: друг из зрителя ─────────────────────────────────────

view3 = rc.AccessView(vc)
itx3 = FakeItx(1, values=["3"], guild=guild)
asyncio.run(view3._grant(itx3, "friend"))
info = rc._rooms(601)["700"]
check("friend moved out of viewers", rc._access_ids(info, "viewers") == [])
check("friend back", rc._access_ids(info, "friends") == [3])

# ── Убрать доступ ───────────────────────────────────────────────────────────

view4 = rc.AccessView(vc)
itx4 = FakeItx(1, values=["3"], guild=guild)
asyncio.run(view4._remove(itx4))
check("remove resets overwrite", vc.perms.get(3) == {"overwrite": None}, str(vc.perms.get(3)))
info = rc._rooms(601)["700"]
check("remove clears lists", rc._access_ids(info, "friends") == [] and rc._access_ids(info, "viewers") == [])

# ── Владельца и партнёра в список не пускаем ─────────────────────────────────

rc._save_rooms(601, {"700": {"owner_id": 1, "partner_id": 2}})
view5 = rc.AccessView(vc)
itx5 = FakeItx(1, values=["1", "2"], guild=guild)
asyncio.run(view5._grant(itx5, "friend"))
check("owner/partner skipped", 1 not in vc.perms and 2 not in vc.perms)
check("skip answered", bool(itx5.response.sent))

# ── Бота в доступ не пускаем ────────────────────────────────────────────────

guild.members[10] = FakeMember(10, "bot", bot=True)
view6 = rc.AccessView(vc)
itx6 = FakeItx(1, values=["10"], guild=guild)
asyncio.run(view6._grant(itx6, "friend"))
check("bot skipped", 10 not in vc.perms)

# ── Лимит: возврат в существующий уголок ────────────────────────────────────

class LimitGuild(FakeGuild):
    def __init__(self, gid, members=()):
        super().__init__(gid, members)
        self.panel = None

    def get_channel(self, cid):
        if cid == 4242:
            return self.panel
        return super().get_channel(cid)


limit_guild = LimitGuild(602, [FakeMember(1, "owner")])
existing = FakeVC(602, 800, limit_guild)
limit_guild.channels[800] = existing
cog = rc.Rooms.__new__(rc.Rooms)
member = FakeMember(1, "owner")
asyncio.run(cog._room_limit_refused(member, limit_guild, {}, 1, existing))
check("limit moves to existing", member.moved and member.moved[0][0] is existing, str(member.moved))
check("limit sends dm", bool(member.sent))
check("limit embed title", "Лимит" in member.sent[0]["embed"].title, member.sent[0]["embed"].title)

member2 = FakeMember(5, "solo")
asyncio.run(cog._room_limit_refused(member2, limit_guild, {}, 2, None))
check("limit no room no move", member2.moved == [])
check("limit no room explains", "освободи" in member2.sent[0]["embed"].description.lower())

# ── Слушатель: при лимите канал не создаётся ────────────────────────────────

class ListenerGuild(FakeGuild):
    def __init__(self, gid, members=()):
        super().__init__(gid, members)
        self.created = []

    async def create_voice_channel(self, *a, **kw):
        self.created.append((a, kw))
        return FakeVC(self.id, 999, self)


listener_guild = ListenerGuild(603)
trigger = FakeVC(603, 1, listener_guild)
category = FakeVC(603, 2, listener_guild)
panel_ch = FakeVC(603, 3, listener_guild)
existing_room = FakeVC(603, 800, listener_guild)
existing_room.members = [FakeMember(7, "guest")]  # в уголке гости — не «пустой возврат»
for ch in (trigger, category, panel_ch, existing_room):
    listener_guild.channels[ch.id] = ch

listener_cfg = rc._cfg(603)
listener_cfg.update({
    "trigger_channel_id": 1,
    "category_id": 2,
    "panel_channel_id": 3,
    "couple_trigger_id": 0,
    "room_limit_per_user": 1,
})
rc._save_cfg(603, listener_cfg)
rc._save_rooms(603, {"800": {"owner_id": 42, "kind": "single"}})

listener_member = FakeMember(42, "owner")
listener_member.guild = listener_guild
before = SimpleNamespace(channel=None)
after = SimpleNamespace(channel=trigger)
asyncio.run(cog.on_voice_state_update(listener_member, before, after))
check("listener creates no room at limit", listener_guild.created == [])
check("listener moves to own room", listener_member.moved and listener_member.moved[0][0] is existing_room)
check("listener warns owner", bool(listener_member.sent))

# ── Звук: право Speak и серверные мьюты ─────────────────────────────────────

class Rank:
    def __init__(self, n):
        self.n = n

    def __ge__(self, other):
        return self.n >= other.n


class AudioMember:
    def __init__(self, uid, mute=False, rank=1, bot=False):
        self.id = uid
        self.bot = bot
        self.voice = SimpleNamespace(mute=mute)
        self.top_role = Rank(rank)
        self.edits = []

    async def edit(self, **kw):
        self.edits.append(kw)


class AudioGuild:
    def __init__(self):
        self.id = 604
        self.default_role = SimpleNamespace(id=0)
        self.me = SimpleNamespace(
            guild_permissions=SimpleNamespace(mute_members=True),
            top_role=Rank(5),
        )


class AudioVC:
    def __init__(self, guild):
        self.guild = guild
        self.id = 900
        self.members = []
        self.overwrites = {0: discord.PermissionOverwrite(speak=False)}
        self.perms = []

    def overwrites_for(self, target):
        return self.overwrites.get(
            getattr(target, "id", target), discord.PermissionOverwrite()
        )

    async def set_permissions(self, target, overwrite=None, reason=None):
        self.perms.append((target, overwrite, reason))
        self.overwrites[getattr(target, "id", target)] = overwrite


ag = AudioGuild()
av = AudioVC(ag)
check("allow speak sets true", asyncio.run(rc._allow_speak(av, ag)) is True)
check("allow speak overwrite", av.overwrites[0].speak is True)
check("allow speak idempotent", asyncio.run(rc._allow_speak(av, ag)) is False)

ag2 = AudioGuild()
av2 = AudioVC(ag2)
muted = AudioMember(3, mute=True, rank=3)
quiet = AudioMember(4, mute=False, rank=2)
high = AudioMember(5, mute=True, rank=9)
bot_m = AudioMember(6, mute=True, rank=1, bot=True)
av2.members = [muted, quiet, high, bot_m]
av2.overwrites[3] = discord.PermissionOverwrite(speak=False, connect=True)
result = asyncio.run(rc._fix_room_audio(av2, "owner"))
check("audio fixes speak", result["permission"] is True)
check("audio clears personal", result["personal"] == 1, str(result["personal"]))
check("audio unmutes", result["unmuted"] == 1, str(result["unmuted"]))
check("audio denies high role", result["denied"] == 1, str(result["denied"]))
check("audio no errors", result["errors"] == 0, str(result["errors"]))
check("audio member unmuted", muted.edits and muted.edits[0].get("mute") is False, str(muted.edits))
check("audio high role untouched", high.edits == [])
check("audio bot untouched", bot_m.edits == [])
personal_ow = av2.overwrites[3]
check("audio keeps other perms", personal_ow.speak is None and personal_ow.connect is True)
embed_text = rc._voice_result_embed(result).description
check("audio embed unmuted", "Серверных мьютов снято: **1**" in embed_text, embed_text[:80])
check("audio embed denied", "Не смог" in embed_text)

clean_guild = AudioGuild()
clean_vc = AudioVC(clean_guild)
clean_vc.overwrites[0] = discord.PermissionOverwrite(speak=True)
clean_vc.members = [AudioMember(7, mute=False)]
clean_result = asyncio.run(rc._fix_room_audio(clean_vc, "owner"))
check("audio clean room", not any(clean_result.values()), str(clean_result))
check("audio clean text", "Всё уже было в порядке" in rc._voice_result_embed(clean_result).description)

# ── Замок: allow ролей не должен пускать в закрытую комнату ──────────────────

class LockRole:
    def __init__(self, rid, default=False):
        self.id = rid
        self.permissions = SimpleNamespace()
        self.is_default = lambda: default
        self.managed = False


class LockMember:
    def __init__(self, uid, bot=False):
        self.id = uid
        self.bot = bot
        self.roles = []
        self.moved = []

    async def move_to(self, channel, **kw):
        self.moved.append(channel)


class LockGuild:
    def __init__(self):
        self.id = 999
        self.default_role = LockRole(0, default=True)
        self.roles = {}
        self.members = {}

    def get_role(self, rid):
        return self.roles.get(rid)

    def get_member(self, uid):
        return self.members.get(uid)


class LockVC:
    def __init__(self, guild):
        self.id = 500
        self.guild = guild
        self.members = []
        self.overwrites = {}

    def overwrites_for(self, target):
        return self.overwrites.get(target, discord.PermissionOverwrite())

    async def set_permissions(self, target, overwrite=None, reason=None):
        self.overwrites[target] = overwrite


lg = LockGuild()
everyone = lg.default_role
verified = LockRole(5)
quiet = LockRole(6)
lg.roles = {5: verified, 6: quiet}
owner = LockMember(1)
friend = LockMember(2)
twink = LockMember(3)
stranger = LockMember(4)
lg.members = {1: owner, 2: friend, 3: twink, 4: stranger}
lvc = LockVC(lg)
lvc.overwrites = {
    everyone: discord.PermissionOverwrite(connect=True),
    verified: discord.PermissionOverwrite(connect=True),
    quiet: discord.PermissionOverwrite(connect=False),
    owner: discord.PermissionOverwrite(connect=True),
    friend: discord.PermissionOverwrite(connect=True),
    twink: discord.PermissionOverwrite(connect=True),
}
lvc.members = [owner, friend, twink, stranger]
lock_info = {"owner_id": 1, "friends": [2]}

check(
    "keep owner partner friends",
    rc._keep_on_lock({"owner_id": 1, "partner_id": 9, "friends": [2, "3"]})
    == {1, 9, 2, 3},
)

lock_res = asyncio.run(rc._seal_room(lvc, locked=True, info=lock_info))
check("lock denies everyone", lvc.overwrites[everyone].connect is False)
check("lock overrides role allow", lvc.overwrites[verified].connect is False)
check("lock keeps role deny", lvc.overwrites[quiet].connect is False)
check("lock keeps owner", lvc.overwrites[owner].connect is True)
check("lock keeps friend", lvc.overwrites[friend].connect is True)
check("lock denies member allow", lvc.overwrites[twink].connect is False)
check(
    "lock kicks strangers",
    twink.moved == [None] and stranger.moved == [None],
    str((twink.moved, stranger.moved)),
)
check("lock keeps own inside", owner.moved == [] and friend.moved == [])
check(
    "lock remembers what changed",
    lock_res["saved"] == {"roles": [5], "members": [3]},
    str(lock_res["saved"]),
)

lock_info["lock_saved"] = lock_res["saved"]
unlock_res = asyncio.run(rc._seal_room(lvc, locked=False, info=lock_info))
check("unlock opens everyone", lvc.overwrites[everyone].connect is None)
check("unlock restores role allow", lvc.overwrites[verified].connect is True)
check("unlock restores member allow", lvc.overwrites[twink].connect is True)
check("unlock keeps old deny", lvc.overwrites[quiet].connect is False)
check("unlock counts restored", unlock_res["roles"] == 1 and unlock_res["members"] == 1)

lock_src = open("cogs/rooms.py", encoding="utf-8").read()
check(
    "lock button uses sealer",
    "await _seal_room(vc, locked=not currently_locked, info=info)" in lock_src,
)
check("lock state persisted", 'entry["locked"] = not currently_locked' in lock_src)
check("lock saved for unlock", 'entry["lock_saved"] = result["saved"]' in lock_src)

# ── Приватность «🤫 Для друзей»: скрыть от ролей, запомнить, вернуть ─────────

pgu = LockGuild()
peveryone = pgu.default_role
prole = LockRole(5)
pgu.roles = [prole]
pgu.get_role = lambda rid: prole if rid == 5 else None
powner = LockMember(1)
pviewer = LockMember(2)
pvc = LockVC(pgu)
pvc.overwrites = {
    peveryone: discord.PermissionOverwrite(view_channel=None, speak=True),
    prole: discord.PermissionOverwrite(view_channel=True),
    powner: discord.PermissionOverwrite(view_channel=True, connect=True),
    pviewer: discord.PermissionOverwrite(view_channel=True, connect=False),
}
pinfo = {"owner_id": 1, "viewers": [2], "private": False}
pres = asyncio.run(rc._set_room_private(pvc, pgu, pinfo, True))
check("private hides everyone", pvc.overwrites[peveryone].view_channel is False)
check("private hides role allow", pvc.overwrites[prole].view_channel is False)
check("private keeps owner", pvc.overwrites[powner].view_channel is True)
check("private keeps viewer", pvc.overwrites[pviewer].view_channel is True)
check("private remembers role allow", pres["saved"] == {"5": True}, str(pres["saved"]))
check("private keeps speak flag", pvc.overwrites[peveryone].speak is True)

pinfo["private"] = True
pinfo["private_saved"] = pres["saved"]
pres2 = asyncio.run(rc._set_room_private(pvc, pgu, pinfo, False))
check("unhide shows everyone", pvc.overwrites[peveryone].view_channel is None)
check("unhide restores role allow", pvc.overwrites[prole].view_channel is True)
check("unhide keeps owner", pvc.overwrites[powner].view_channel is True)
check("unhide reports roles", pres2["roles"] == 1, str(pres2))

# Role that inherited allow (no overwrite) — after hide overwrite is False,
# after unhide it is removed entirely.
pgu2 = LockGuild()
inherited = LockRole(6)
pgu2.roles = [inherited]
pgu2.get_role = lambda rid: inherited if rid == 6 else None
pvc2 = LockVC(pgu2)
pvc2.overwrites = {pgu2.default_role: discord.PermissionOverwrite()}
pres3 = asyncio.run(rc._set_room_private(pvc2, pgu2, {"owner_id": 1}, True))
check("inherited role hidden", pvc2.overwrites[inherited].view_channel is False)
check("inherited role saved none", pres3["saved"] == {"6": None}, str(pres3["saved"]))
asyncio.run(rc._set_room_private(pvc2, pgu2, {"private_saved": pres3["saved"]}, False))
check("inherited role restored", pvc2.overwrites.get(inherited) is None)

check("private state saved", 'entry["private"] = hide' in lock_src)
check("private uses helper", "_set_room_private(vc, guild, info, hide)" in lock_src)
check("private button defers", "defer(ephemeral=True)" in lock_src)
check(
    "rooms survive empty",
    "Уголок опустел" not in lock_src and "Гнёздышко опустело" not in lock_src,
)
check("empty own room reused", "reuse = vc_old" in lock_src)
check("channel delete cleans record", "on_guild_channel_delete" in lock_src)

# ── Кик: без мьюта ──────────────────────────────────────────────────────────

src = open("cogs/rooms.py", encoding="utf-8").read()
i_kick = src.find("class KickSelectView")
i_access = src.find("# ── Доступ: друзья")
kick_src = src[i_kick:i_access]
check("kick moves out", "move_to(None" in kick_src)
check("kick has no mute", "mute" not in kick_src.lower(), kick_src.lower()[:80])

# ── Настройка и регистрация ─────────────────────────────────────────────────

check("setup has room_limit", "room_limit: app_commands.Range[int, 1, 5] = None" in src)
check("setup stores room_limit", 'cfg["room_limit_per_user"] = int(room_limit)' in src)
check("listener enforces limit", "_room_limit_refused(member, guild, cfg, limit, existing)" in src)
check("limit ignores couple nest", 'info.get("kind") != "couple"' in src)
check("access button wired", 'self.children[6].custom_id = f"room_access_{cid}"' in src)
check("voice button wired", 'self.children[7].custom_id = f"room_voice_{cid}"' in src)
check("voice button uses helper", "_fix_room_audio(vc, interaction.user)" in src)
check("old rooms repaired on start", "Ремонт звука в старых уголках" in src)
check(
    "creation allows speak",
    src.count("_allow_speak(vc, guild") >= 2,
    str(src.count("_allow_speak(vc, guild")),
)


async def load_cog():
    import discord
    from discord.ext import commands

    bt = commands.Bot(command_prefix="!", intents=discord.Intents.default())
    await bt.load_extension("cogs.rooms")
    return bt


bt = asyncio.run(load_cog())
names = {c.name for c in bt.tree.get_commands()}
check(
    "commands still load",
    {"my_room", "setup_rooms", "rooms", "marry", "divorce", "marriage", "couples", "setup_couples"} <= names,
    str(sorted(names)),
)

cjk = len(re.findall(r"[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7af]", src))
check("no CJK", cjk == 0, str(cjk))

print(f"\nВсего провалов: {len(fails)}")
if fails:
    print("Провалились: " + ", ".join(fails))
sys.exit(1 if fails else 0)
