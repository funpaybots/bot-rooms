# -*- coding: utf-8 -*-
"""Запечатать открытый сюжет в assets/dedmoroz_story.dat.

Использование:
    python tools/seal_story.py                  # ключ из data/dedmoroz.key или новый
    python tools/seal_story.py --key ПАРОЛЬ     # задать ключ вручную

Открытый data/dedmoroz_story.json остаётся только локально: data/ в .gitignore.
На хосте нужен DEDMOROZ_KEY с тем же значением.
"""

from __future__ import annotations

import argparse
import json
import os
import secrets
import sys

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

from dedmoroz_core import KEY_PATH, PLAIN_PATH, SEALED_PATH, load_plain, seal_payload


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--key", default="")
    parser.add_argument("--plain", default=PLAIN_PATH)
    parser.add_argument("--out", default=SEALED_PATH)
    args = parser.parse_args()

    key = args.key.strip()
    if not key:
        if os.path.exists(KEY_PATH):
            with open(KEY_PATH, encoding="utf-8") as f:
                key = f.read().strip()
        else:
            key = secrets.token_urlsafe(32)
            os.makedirs(os.path.dirname(KEY_PATH), exist_ok=True)
            with open(KEY_PATH, "w", encoding="utf-8") as f:
                f.write(key)
    if not key:
        print("Нет ключа.")
        return 1

    story = load_plain(args.plain)
    raw = json.dumps(story, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    blob = seal_payload(raw, key)

    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(blob, f, ensure_ascii=False)
    print(f"Запечатано: {args.out}")
    print(f"Байт: {len(raw)} → {len(blob['data'])} (base64)")
    print(f"Ключ: {key}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
