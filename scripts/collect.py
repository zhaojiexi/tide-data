"""Collect a reusable, all-ranks ARAMKit snapshot. Requires Python 3.10+ only."""

import argparse
import hashlib
import json
import re
import time
from bisect import bisect_right
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from http.client import HTTPException
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


ROOT = Path(__file__).resolve().parents[1]
KIT = "https://data.aramkit.cn/"
# Increment for a transformation change that should republish the same upstream batch.
COLLECTOR_REVISION = 4
WEAPON_OF_DESTINY = 3081
ARAMHEX = "https://raw.githubusercontent.com/czgreat/aramhex-data/"
PENTAKILL_IDS = ("3170", "3171", "3172", "3173")

# Static Chinese labels from Tencent. Match statistics still use ARAMKit's batch.
SPELL_SOURCE = "https://game.gtimg.cn/images/lol/act/img/js/summonerskillList/summonerskill_list.js"
SPELL_NAMES = {
    "1": "净化", "4": "闪现", "6": "幽灵疾步", "7": "治疗术",
    "13": "清晰术", "14": "引燃", "21": "屏障", "32": "标记",
}

# GB2312 level-one characters are grouped by pinyin. Handle the other characters
# in champion names explicitly so search by initials also works offline.
INITIALS = "abcdefghjklmnopqrstwxyz"
INITIAL_BOUNDARIES = [ch.encode("gb2312") for ch in "啊芭擦搭蛾发噶哈击喀垃妈拿哦啪期然撒塌挖昔压匝"]
EXTRA_INITIALS = {
    "蓓": "b", "黛": "d", "芙": "f", "斐": "f", "彗": "h", "羁": "j", "迦": "j",
    "珏": "j", "皎": "j", "婕": "j", "鲛": "j", "铠": "k", "蔻": "k", "璐": "l",
    "籁": "l", "翎": "l", "菈": "l", "冥": "m", "咪": "m", "芮": "r", "镕": "r",
    "娑": "s", "殇": "s", "雯": "w", "薇": "w", "娅": "y", "芸": "y", "魇": "y",
    "垭": "y", "长": "z",
}


def download(url):
    for attempt in range(3):
        try:
            request = Request(url, headers={"User-Agent": "Tide-Statistics/1.0"})
            with urlopen(request, timeout=20) as response:
                return response.read()
        except (URLError, TimeoutError, ConnectionError) as exc:
            if isinstance(exc, HTTPError) and exc.code < 500 and exc.code != 429:
                raise
            if attempt == 2:
                raise
            time.sleep(8 * (attempt + 1))


def encode(value):
    return (json.dumps(value, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")


def write_file(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        staged = Path(stream.name)
        stream.write(data)
    try:
        staged.replace(path)
    finally:
        staged.unlink(missing_ok=True)


def initials(text):
    letters = []
    for ch in text:
        if ch in EXTRA_INITIALS:
            letters.append(EXTRA_INITIALS[ch])
        else:
            encoded = ch.encode("gb2312", errors="ignore")
            if INITIAL_BOUNDARIES[0] <= encoded < b"\xd8\xa1":
                letters.append(INITIALS[bisect_right(INITIAL_BOUNDARIES, encoded) - 1])
    return "".join(letters)


def metadata(resource_path, cache):
    def read(name):
        path = resource_path + "/zh-CN/resources/" + name + ".json"
        local = cache / path
        blob = local.read_bytes() if local.exists() else download(KIT + path)
        rows = json.loads(blob)
        if not isinstance(rows, dict) or not rows:
            raise ValueError(f"Invalid {name} catalogue")
        for key, row in rows.items():
            if not re.fullmatch(r"[0-9]+", key) or not row["name"].strip():
                raise ValueError(f"Invalid {name} resource: {key}")
        if not local.exists():
            write_file(local, blob)
        return rows

    heroes = {}
    for hid, row in read("champions").items():
        # The zh-CN resource stores the personal name in title, e.g. 亚索.
        name, title = row["title"].strip(), row["name"].strip()
        if not name or hid == "0":
            raise ValueError(f"Invalid champion {hid}")
        keys = [name, title, row["riotId"], row["slug"], initials(name), initials(title)]
        heroes[hid] = {"name": name, "title": title, "keywords": ",".join(keys)}
    augments = {}
    for aid, row in read("augments").items():
        if row["rarity"] not in {"silver", "gold", "prismatic"}:
            raise ValueError(f"Unknown rarity for augment {aid}")
        augments[aid] = {"name": row["name"], "rarity": row["rarity"]}
    items = read("items")
    return heroes, augments, items


def result(row):
    win = row["winRate"]
    count = row["sampleCount"]
    if type(win) not in (int, float) or not 0 <= win <= 1 or type(count) is not int or count < 1:
        raise ValueError(f"Invalid record with win rate {win} and count {count}")
    return [win, count]


def pentakill_header(patch, seq, stamp):
    if (type(seq) is not int or not 0 < seq <= 2_147_483_647 or not isinstance(stamp, str)
            or datetime.fromisoformat(stamp).tzinfo is None):
        raise ValueError("Invalid AramHex sequence or timestamp")
    return {
        "schema": 1, "source": "https://github.com/czgreat/aramhex-data",
        "license": "CC BY-NC 4.0", "region": "CN", "patch": patch,
        "seq": seq, "snapshotAt": stamp,
    }


def pentakill_rows(table, heroes, *, packed=False):
    """Keep map bonuses out of the regular augment catalogue and stage tables."""
    if not isinstance(table, dict) or (packed and set(table) != set(heroes)):
        raise ValueError("Invalid Pentakill champion table")
    output = {}
    for hid in sorted(heroes, key=int):
        choices = table[hid]
        if not isinstance(choices, dict) or (packed and set(choices).difference(PENTAKILL_IDS)):
            raise ValueError(f"Invalid Pentakill choices for {hid}")
        rows = {}
        for aid in PENTAKILL_IDS:
            if aid not in choices:
                continue
            row = choices[aid]
            if packed:
                if not isinstance(row, list) or len(row) != 3:
                    raise ValueError("Invalid cached Pentakill row")
                rate, games, low = row
            else:
                rate, games, low = row["win_rate"], row["games"], row["low_sample"]
            if (type(games) is not int or not 0 < games <= 2_147_483_647
                    or type(rate) not in (int, float) or not 0 <= rate <= 1
                    or low is not (games < 3000)):
                raise ValueError(f"Invalid Pentakill sample for {hid}/{aid}")
            # The source rounds to six decimals. A compact snapshot omits wins.
            wins = round(rate * games) if packed else row["wins"]
            if (type(wins) is not int or not 0 <= wins <= games
                    or abs(rate - wins / games) > 0.000000500001):
                raise ValueError(f"Inconsistent Pentakill win rate for {hid}/{aid}")
            rows[aid] = [rate, games, low]
        if not rows:
            raise ValueError(f"No Pentakill statistics for {hid}")
        output[hid] = rows
    return output


def pentakill_stats(patch, heroes, previous_blob):
    fallback = None
    if previous_blob:
        try:
            old = json.loads(previous_blob)
            cached = old.get("pentakill")
            if old.get("patch") == patch and cached is not None:
                header = pentakill_header(patch, cached["seq"], cached["snapshotAt"])
                if (type(cached["schema"]) is not int
                        or any(cached.get(k) != value for k, value in header.items())):
                    raise ValueError("Invalid cached Pentakill metadata")
                fallback = {**header, "heroes": pentakill_rows(cached["heroes"], heroes, packed=True)}
        except (ValueError, KeyError, TypeError, AttributeError, RecursionError) as exc:
            print(f"Skipping invalid cached Pentakill data: {exc}")

    try:
        index = json.loads(download(ARAMHEX + "main/latest.json"))
        path = f"patches/{patch}/normal"
        if (type(index["schema_version"]) is not int or index["schema_version"] != 1
                or index["patch"] != patch or index["mode"] != "normal" or index["path"] != path):
            raise ValueError("Incompatible AramHex manifest")
        seq = index["seq"]
        header = pentakill_header(patch, seq, index["snapshot_at"])
        if fallback and seq <= fallback["seq"]:
            return fallback
        meta = index["files"]["hero_augments.json"]
        raw = download(ARAMHEX + f"data-v{seq}/{path}/hero_augments.json")
        if (type(meta["size"]) is not int or len(raw) != meta["size"]
                or hashlib.sha256(raw).hexdigest() != meta["sha256"]):
            raise ValueError("Invalid AramHex size or checksum")
        return {**header, "heroes": pentakill_rows(json.loads(raw), heroes)}
    except (OSError, HTTPException, ValueError, KeyError, TypeError, RecursionError) as exc:
        print(f"Pentakill refresh failed: {exc}. " +
              ("Keeping same-patch statistics." if fallback else "Omitting map statistics."))
        return fallback


def destiny_items(equipment, items):
    # Use only explicitly attributed first items. Three-item build routes have
    # different denominators and may include some of the same matches.
    first = equipment.get("unfiltered", {}).get("slots", {}).get("1", [])
    rows, seen = [], set()
    for item in first:
        for stat in item.get("augmentSpecific", []):
            if stat.get("id") != WEAPON_OF_DESTINY or stat.get("slot") != 1:
                continue
            if type(stat["id"]) is not int or type(stat["slot"]) is not int:
                raise ValueError("Invalid Weapon of Destiny attribution")
            item_id = item["id"]
            if type(item_id) is not int or item_id <= 0 or str(item_id) not in items:
                raise ValueError(f"Invalid Weapon of Destiny item {item_id}")
            if item_id in seen:
                raise ValueError(f"Duplicate Weapon of Destiny item {item_id}")
            seen.add(item_id)
            rows.append([item_id, *result(stat)])
    return rows


def champion_stats(detail, champion, items):
    stats = detail["champion"]["stats"]
    win, games = result(stats)
    augments = {}
    for row in detail["augments"]["all"]:
        if str(row["id"]) not in PENTAKILL_IDS:
            augments[str(row["id"])] = [result(row), None, None, None, None]
    for stage, rows in detail["augments"]["stages"].items():
        if stage not in {"1", "2", "3", "4"}:
            raise ValueError(f"Unknown augment stage {stage}")
        for row in rows:
            if str(row["id"]) not in PENTAKILL_IDS:
                augments[str(row["id"])][int(stage)] = result(row)

    pairs = []
    for row in detail["augmentCombinations"]:
        left, right = sorted(row["augmentIds"])
        if str(left) in PENTAKILL_IDS or str(right) in PENTAKILL_IDS:
            continue
        if left == right:
            raise ValueError("Duplicate augment in pair")
        pairs.append([left, right, *result(row)])

    equipment, boots = [], []
    for row in detail["items"]["filtered"]["all"]:
        item_id = row["id"]
        item = items[str(item_id)]
        target = boots if "Boots" in item["categories"] else equipment
        target.append([item_id, *result(row)])

    spells = []
    for row in detail.get("summoners", []):
        ids = [spell["id"] for spell in row["spells"]]
        pick = row["pickRate"]
        if (len(ids) != 2 or any(type(i) is not int for i in ids) or ids[0] == ids[1]
                or type(pick) not in (int, float) or not 0 <= pick <= 1):
            raise ValueError("Invalid summoner spell combination")
        if not all(str(spell) in SPELL_NAMES for spell in ids):
            raise ValueError(f"Update the spell catalogue for IDs {ids}")
        spells.append([ids, *result(row), pick])

    builds, styles = [], []
    most_played = None
    for style in detail["builds"]["filtered"]["archetypes"]:
        for profile in style["profiles"]:
            for route in profile["routes"]:
                ids = [item["id"] for item in route["purchaseOrder"]]
                if len(ids) != 3:
                    raise ValueError("Unexpected purchase order")
                builds.append([ids, *result(route)])
                styles.append(style["key"])
                # A route's pickRate is relative to its own profile. Compare counts
                # across profiles to find the most common order for this champion.
                if most_played is None or route["sampleCount"] > most_played["sampleCount"]:
                    most_played = route
    starters = []
    if most_played:
        for row in most_played.get("starters", []):
            ids = [item["id"] for item in row["items"]]
            if any(type(i) is not int or str(i) not in items for i in ids):
                raise ValueError(f"Invalid starter items {ids}")
            if ids:
                starters.append([ids, *result(row)])
    skills = []
    for row in detail["skills"]:
        order = row["order"].split(">")
        if len(order) >= 2:
            skills.append([*order[:2], *result(row)])
    if not augments:
        raise ValueError(f"No augment data for {champion['name']}")
    return {
        "name": champion["name"], "title": champion["title"],
        "keywords": champion.get("keywords", ""), "rank": detail["champion"]["rank"],
        "tier": detail["champion"]["tier"], "pick": stats["pickRate"],
        "win": win, "games": games, "augments": augments, "pairs": pairs,
        "items": equipment, "boots": boots, "builds": builds,
        "buildStyles": styles, "skills": skills, "spells": spells, "starters": starters,
        "destinyItems": destiny_items(detail["items"], items),
    }


def version_key(header):
    if not re.fullmatch(r"[0-9]{1,3}\.[0-9]{1,3}", header["patch"]):
        raise ValueError("Invalid game patch")
    if any(type(header[key]) is not int or header[key] <= 0 for key in ("build", "publicSeq")):
        raise ValueError("Invalid upstream version number")
    return (
        tuple(map(int, header["patch"].split("."))),
        date.fromisoformat(header["date"]), date.fromisoformat(header["publicDate"]),
        header["build"], header["publicSeq"],
    )


def snapshot_header(batch):
    patch = batch["version"]
    day = date.fromisoformat(batch["dataDate"])
    for key, directory in (("dataPath", "data"), ("resourcePath", "resources")):
        prefix = re.escape(f"{directory}/{patch}-")
        if not re.fullmatch(prefix + r"[a-zA-Z0-9_-]+", batch[key]):
            raise ValueError(f"Unexpected ARAMKit path for {key}")
    seq = int(day.strftime("%Y%m%d")) * 100 + COLLECTOR_REVISION
    if not 1 <= COLLECTOR_REVISION <= 99 or seq > 2_147_483_647:
        raise ValueError("Invalid revision for the client's Int32 manifest")
    return {
        "schema": 1, "patch": batch["version"], "date": batch["dataDate"],
        "publicDate": batch["dataDate"], "revision": batch["dataPath"].split("/")[-1],
        "resourceRevision": batch["resourcePath"].split("/")[-1],
        "build": batch["buildTimeUnixMs"], "publicSeq": seq,
    }


def collect(output, cache):
    kit_index = json.loads(download(KIT + "data/versions.json"))
    batch = next(row for row in kit_index["versions"] if row["version"] == kit_index["latest"])
    header = snapshot_header(batch)
    manifest = output / "manifest.json"
    snapshot = output / "stats.json"
    current = version_key(header)
    previous_blob = None
    if manifest.exists():
        previous = json.loads(manifest.read_bytes())
        if any(new < old for new, old in zip(current, version_key(previous))):
            raise ValueError("Upstream returned an older batch. Existing statistics retained.")
        if snapshot.exists() and previous["patch"] == header["patch"]:
            blob = snapshot.read_bytes()
            if len(blob) == previous.get("size") and hashlib.sha256(blob).hexdigest() == previous.get("sha256"):
                if all(previous.get(k) == v for k, v in header.items()):
                    print(f"Already current: {header['revision']}")
                    return
                previous_blob = blob

    names, augments, items = metadata(batch["resourcePath"], cache)
    cache_dir = cache / batch["dataPath"]

    def load(hid):
        path = cache_dir / (hid + ".json")
        if path.exists():
            blob = path.read_bytes()
        else:
            try:
                url = KIT + batch["dataPath"] + f"/stats/all/champion-details/{hid}.json"
                blob = download(url)
            finally:
                time.sleep(1.2)
        detail = json.loads(blob)
        if str(detail["champion"]["id"]) != hid:
            raise ValueError(f"Unexpected champion detail for {hid}")
        hero = champion_stats(detail, names[hid], items)
        if not path.exists():
            write_file(path, blob)
        return hid, hero

    print(f"Reading {len(names)} heroes for {header['revision']}", flush=True)
    with ThreadPoolExecutor(max_workers=2) as pool:
        heroes = dict(pool.map(load, sorted(names, key=int)))
    known_cards = set()
    known_items = set()
    for hero in heroes.values():
        known_cards.update(hero["augments"])
        for left, right, *_ in hero["pairs"]:
            known_cards.update([str(left), str(right)])
        for item, *_ in hero["items"] + hero["boots"] + hero["destinyItems"]:
            known_items.add(str(item))
        for order, *_ in hero["builds"] + hero["starters"]:
            known_items.update(map(str, order))
    if not any(hero["pairs"] for hero in heroes.values()):
        raise ValueError("No augment pairs in snapshot")
    for field in ("spells", "starters", "destinyItems"):
        if not any(hero[field] for hero in heroes.values()):
            raise ValueError(f"No {field} in snapshot; existing statistics retained.")
    sources = {
        "stats": "https://aramkit.cn/zh-CN",
        "index": KIT + "data/versions.json",
        "metadata": KIT + batch["resourcePath"] + "/zh-CN/resources/",
        "spellNames": SPELL_SOURCE,
    }
    doc = {
        **header, "matches": batch["allMatches"], "sources": sources, "heroes": heroes,
        "augments": {key: augments[key] for key in sorted(known_cards)},
        "items": {key: items[key]["name"] for key in sorted(known_items)},
        "spellNames": SPELL_NAMES,
    }
    pentakill = pentakill_stats(header["patch"], heroes, previous_blob)
    if pentakill:
        doc["pentakill"] = pentakill
    data = encode(doc)
    write_file(snapshot, data)
    write_file(manifest, encode({
        **header, "file": "stats.json", "size": len(data), "sha256": hashlib.sha256(data).hexdigest(),
    }))
    print(f"Published {len(heroes)} heroes, {len(known_cards)} augments, {len(data):,} bytes")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "data")
    parser.add_argument("--cache", type=Path, default=ROOT / ".cache")
    args = parser.parse_args()
    collect(args.output, args.cache)
