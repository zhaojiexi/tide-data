"""Collect a reusable, all-ranks ARAMKit snapshot. Requires Python 3.10+ only."""

import argparse
import hashlib
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


ROOT = Path(__file__).resolve().parents[1]
KIT = "https://data.aramkit.cn/"
PUBLIC = "https://raw.githubusercontent.com/czgreat/aramhex-data/main/"
TENCENT = "https://game.gtimg.cn/images/lol/act/img/js/"
SOURCES = {
    "stats": "https://aramkit.cn/zh-CN",
    "metadata": "https://github.com/czgreat/aramhex-data",
    "license": "https://creativecommons.org/licenses/by-nc/4.0/",
    "keywords": TENCENT + "heroList/hero_list.js",
    "supplement": TENCENT + "kiwi/kiwi_augments.json",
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


def metadata(index, public_dir):
    def read(name):
        if public_dir:
            data = (public_dir / name).read_bytes()
        else:
            data = download(PUBLIC + index["path"] + "/" + name)
        if hashlib.sha256(data).hexdigest() != index["files"][name]["sha256"]:
            raise ValueError(f"Metadata integrity check failed for {name}")
        return json.loads(data)

    heroes = read("heroes.json")
    augments = read("augments.json")
    items = read("item_metadata.json")
    keywords = json.loads(download(SOURCES["keywords"]))["hero"]
    for row in keywords:
        if row["heroId"] in heroes:
            heroes[row["heroId"]]["keywords"] = row["keywords"]
    for row in json.loads(download(SOURCES["supplement"])):
        aid = str(row["augmentID"])
        rarity = row["level"].removeprefix("k").lower()
        if aid not in augments and rarity in {"silver", "gold", "prismatic"}:
            augments[aid] = {"name": row["name_cn"], "rarity": rarity}
    return heroes, augments, items


def result(row):
    win = row["winRate"]
    count = row["sampleCount"]
    if not 0 <= win <= 1 or type(count) is not int or count < 1:
        raise ValueError(f"Invalid record with win rate {win} and count {count}")
    return [win, count]


def champion_stats(detail, champion, items):
    stats = detail["champion"]["stats"]
    win, games = result(stats)
    augments = {}
    for row in detail["augments"]["all"]:
        augments[str(row["id"])] = [result(row), None, None, None, None]
    for stage, rows in detail["augments"]["stages"].items():
        if stage not in {"1", "2", "3", "4"}:
            raise ValueError(f"Unknown augment stage {stage}")
        for row in rows:
            augments[str(row["id"])][int(stage)] = result(row)

    pairs = []
    for row in detail["augmentCombinations"]:
        left, right = sorted(row["augmentIds"])
        if left == right:
            raise ValueError("Duplicate augment in pair")
        pairs.append([left, right, *result(row)])

    equipment, boots = [], []
    for row in detail["items"]["filtered"]["all"]:
        item_id = row["id"]
        item = items[str(item_id)]
        target = boots if "Boots" in item.get("types", []) else equipment
        target.append([item_id, *result(row)])

    builds, styles = [], []
    for style in detail["builds"]["filtered"]["archetypes"]:
        for profile in style["profiles"]:
            for route in profile["routes"]:
                ids = [item["id"] for item in route["purchaseOrder"]]
                if len(ids) != 3:
                    raise ValueError("Unexpected purchase order")
                builds.append([ids, *result(route)])
                styles.append(style["key"])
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
        "buildStyles": styles, "skills": skills,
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


def collect(output, cache, public_dir):
    kit_index = json.loads(download(KIT + "data/versions.json"))
    batch = next(row for row in kit_index["versions"] if row["version"] == kit_index["latest"])
    public = json.loads((public_dir / "latest.json").read_bytes() if public_dir else download(PUBLIC + "latest.json"))
    if public["patch"] != batch["version"] or public.get("mode") != "normal":
        raise ValueError("Waiting for matching normal-mode metadata. Existing statistics retained.")
    if not re.fullmatch(r"data/[A-Za-z0-9._-]+", batch["dataPath"]) or ".." in batch["dataPath"]:
        raise ValueError("Unexpected ARAMKit snapshot path")
    header = {
        "schema": 1, "patch": batch["version"], "date": batch["dataDate"],
        "publicDate": public["snapshot_at"][:10], "revision": batch["dataPath"].split("/")[-1],
        "build": batch["buildTimeUnixMs"], "publicSeq": public["seq"],
    }
    manifest = output / "manifest.json"
    snapshot = output / "stats.json"
    current = version_key(header)
    if manifest.exists():
        previous = json.loads(manifest.read_bytes())
        if any(new < old for new, old in zip(current, version_key(previous))):
            raise ValueError("Upstream returned an older batch. Existing statistics retained.")
        if snapshot.exists() and all(previous.get(k) == v for k, v in header.items()):
            if hashlib.sha256(snapshot.read_bytes()).hexdigest() == previous.get("sha256"):
                print(f"Already current: {header['revision']}")
                return

    names, augments, items = metadata(public, public_dir)
    if not names or not all(hid.isdecimal() for hid in names):
        raise ValueError("Invalid champion roster")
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
        for item, *_ in hero["items"] + hero["boots"]:
            known_items.add(str(item))
        for order, *_ in hero["builds"]:
            known_items.update(map(str, order))
    if not any(hero["pairs"] for hero in heroes.values()):
        raise ValueError("No augment pairs in snapshot")
    data = encode({
        **header, "matches": batch["allMatches"], "sources": SOURCES, "heroes": heroes,
        "augments": {key: augments[key] for key in sorted(known_cards)},
        "items": {key: items[key]["name"] for key in sorted(known_items)},
    })
    write_file(snapshot, data)
    write_file(manifest, encode({
        **header, "file": "stats.json", "size": len(data), "sha256": hashlib.sha256(data).hexdigest(),
    }))
    print(f"Published {len(heroes)} heroes, {len(known_cards)} augments, {len(data):,} bytes")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "data")
    parser.add_argument("--cache", type=Path, default=ROOT / ".cache")
    parser.add_argument("--public-dir", type=Path, help="Optional local copy of AramHex public metadata")
    args = parser.parse_args()
    collect(args.output, args.cache, args.public_dir)
