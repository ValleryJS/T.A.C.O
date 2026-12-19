"""Update Ships: download the official RSI ship matrix and save the sizes in data/ships.json.

This is the ONLY part of SC Betty that uses the internet, and it only runs when you start it
(Update Ships.bat). It sends nothing about you: it's a plain download of a public page.
SC Betty itself only ever reads the saved file, so it works offline.

The old file is kept as data/ships.json.bak, and is only replaced if the download looks right.
"""
import json
import os
import time
import urllib.request

URL = "https://robertsspaceindustries.com/ship-matrix/index"
HEADERS = {"User-Agent": "SC-Betty-ship-list/1.0", "Accept": "application/json"}


def slim(entry):
    """Keep only what SC Betty needs from one ship."""
    m = entry.get("manufacturer") or {}
    return {"name": (entry.get("name") or "").strip(),
            "manufacturer_code": m.get("code"),
            "manufacturer": m.get("name"),
            "size": entry.get("size"),
            "type": entry.get("type"),
            "focus": entry.get("focus")}


def download(url=URL, timeout=60):
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = json.load(r)
    if data.get("success") != 1 or not isinstance(data.get("data"), list):
        raise RuntimeError("the ship matrix answered, but not with a ship list")
    ships = [slim(e) for e in data["data"] if e.get("name")]
    if len(ships) < 100:
        raise RuntimeError(f"only {len(ships)} ships in the answer - not saving it")
    return ships


def save(ships, path, source=URL):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    out = {"source": source, "downloaded": time.strftime("%Y-%m-%d %H:%M"),
           "count": len(ships), "ships": sorted(ships, key=lambda s: (s["manufacturer_code"] or "", s["name"]))}
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=1, ensure_ascii=False)
    if os.path.exists(path):
        os.replace(path, path + ".bak")
    os.replace(tmp, path)
    return out
