"""Rebuild site/i18n/<lang>.json from i18n/strings.txt (and i18n/strings_ru.txt).

Edit the translations in those text files, then run:  python tools/build_i18n.py
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LANGS = ["fr", "de", "es", "it", "pt", "nl", "el", "ar", "zh"]
out = {l: {} for l in LANGS + ["ru"]}
for line in (ROOT / "i18n" / "strings.txt").read_text(encoding="utf-8").splitlines():
    if line.startswith("#") or " | " not in line:
        continue
    parts = [p.strip() for p in line.split(" | ")]
    for l, t in zip(LANGS, parts[1:]):
        out[l][parts[0]] = t
ru = ROOT / "i18n" / "strings_ru.txt"
if ru.exists():
    for line in ru.read_text(encoding="utf-8").splitlines():
        if not line.startswith("#") and " | " in line:
            k, v = line.split(" | ", 1)
            out["ru"][k.strip()] = v.strip()
for l, d in out.items():
    # keep keys that exist only in the current file (e.g. added by hand)
    f = ROOT / "site" / "i18n" / f"{l}.json"
    old = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    old.update(d)
    f.write_text(json.dumps(old, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(l, len(old))
