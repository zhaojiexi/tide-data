"""Offline collector checks using synthetic ARAMKit and AramHex responses."""

import hashlib
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import collect  # noqa: E402


BATCH = dict(version="16.24", dataDate="2026-12-17", allMatches=10000,
             buildTimeUnixMs=1797562326339, dataPath="data/16.24-test",
             resourcePath="resources/16.24-test")
CHAMPION = {"name": "亚索", "title": "疾风剑豪"}
ITEMS = {str(i): {"name": str(i), "categories": []} for i in (3032, 6333, 123430, 1036, 3144, 1038)}
ITEMS["1036"]["name"] = "长剑"
ITEMS["3153"] = {"name": "破败王者之刃", "categories": []}
LATEST = "https://raw.githubusercontent.com/czgreat/aramhex-data/main/latest.json"
TAG = "https://raw.githubusercontent.com/czgreat/aramhex-data/data-v28/patches/16.24/normal/hero_augments.json"
STAMP = "2026-12-18T01:00:00+08:00"
BONUS = dict(games=3000, wins=1000, win_rate=.333333, low_sample=False)


def ids(*values):
    return [{"id": value} for value in values]


def detail():
    # A smaller profile can have the highest conditional pick rate and win rate.
    rare = dict(purchaseOrder=ids(6333, 3032, 123430), sampleCount=20, winRate=.8, pickRate=.9,
                starters=[dict(items=ids(1038), sampleCount=15, winRate=.7)])
    common = dict(purchaseOrder=ids(3032, 123430, 6333), sampleCount=300, winRate=.6, pickRate=.4,
                  starters=[dict(items=ids(1036, 1036, 3144), sampleCount=100, winRate=.65)])
    styles = [dict(key="first", profiles=[dict(routes=[rare])]),
              dict(key="second", profiles=[dict(routes=[common])])]
    specific = dict(id=3081, slot=1, winRate=.6255, sampleCount=71)
    first = dict(id=3153, winRate=.5753, sampleCount=380, augmentSpecific=[
        specific, dict(specific, id=3048), dict(specific, slot=2), dict(id=3081, sampleCount=4, winRate=1),
    ])
    return {
        "champion": dict(id=157, rank=1, tier="S", stats=dict(winRate=.59, sampleCount=1000, pickRate=.1)),
        "augments": {"all": [dict(id=i, winRate=.6, sampleCount=150) for i in (1058, 3048, 3081)],
                     "stages": {"1": [dict(id=1058, winRate=.64, sampleCount=50)]}},
        "augmentCombinations": [dict(augmentIds=[3048, 1058], winRate=.7, sampleCount=10)],
        "items": {"filtered": {"all": [dict(id=3032, winRate=.6, sampleCount=500)]},
                  "unfiltered": {"slots": {"1": [first, dict(id=3032)],
                                           "2": [dict(first, id=6333)]}}},
        "builds": {"filtered": {"archetypes": styles}},
        "summoners": [dict(spells=ids(4, 32), sampleCount=900, winRate=.59, pickRate=.9)],
        "skills": [dict(order="E>Q>W", winRate=.61, sampleCount=700)],
    }


def most_played(raw):
    return raw["builds"]["filtered"]["archetypes"][1]["profiles"][0]["routes"][0]


class ChampionTests(unittest.TestCase):
    def test_map_bonuses_excluded_from_regular_stats(self):
        data = detail()
        for aid in range(3170, 3174):
            bonus = dict(id=aid, winRate=.5, sampleCount=4)
            data["augments"]["all"].append(bonus)
            data["augments"]["stages"]["1"].append(bonus)
            for other in (1058, 4000):
                data["augmentCombinations"].append(dict(augmentIds=[aid, other], winRate=.5, sampleCount=4))
        self.assertEqual(collect.champion_stats(data, CHAMPION, ITEMS),
                         collect.champion_stats(detail(), CHAMPION, ITEMS))

    def test_destiny_uses_only_explicit_first_item_stats(self):
        data = detail()
        self.assertEqual(collect.champion_stats(data, CHAMPION, ITEMS)["destinyItems"], [[3153, .6255, 71]])
        first = data["items"]["unfiltered"]["slots"]["1"]
        first.extend(dict(id=i, augmentSpecific=[dict(id=3081, slot=1, winRate=.5, sampleCount=8)])
                     for i in (6333, 3032, 123430))
        hero = collect.champion_stats(data, CHAMPION, ITEMS)
        self.assertEqual([row[0] for row in hero["destinyItems"]], [3153, 6333, 3032, 123430])
        self.assertEqual(hero["items"], [[3032, .6, 500]])
        data["items"]["unfiltered"]["all"] = first
        del data["items"]["unfiltered"]["slots"]["1"]
        self.assertEqual(collect.champion_stats(data, CHAMPION, ITEMS)["destinyItems"], [])

    def test_destiny_invalid_or_duplicate_rows_rejected(self):
        for field, bad in (("item", "3153"), ("item", 999999), ("item", True),
                           ("slot", True), ("winRate", False), ("winRate", 1.2), ("sampleCount", 0)):
            with self.subTest(field=field, bad=bad):
                data = detail()
                item = data["items"]["unfiltered"]["slots"]["1"][0]
                if field == "item":
                    item["id"] = bad
                else:
                    item["augmentSpecific"][0][field] = bad
                with self.assertRaises(ValueError):
                    collect.champion_stats(data, CHAMPION, ITEMS)
        data = detail()
        first = data["items"]["unfiltered"]["slots"]["1"]
        first.append(first[0])
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            collect.champion_stats(data, CHAMPION, ITEMS)

    def test_spells_and_starters_from_most_played_route(self):
        hero = collect.champion_stats(detail(), CHAMPION, ITEMS)
        self.assertEqual(hero["spells"], [[[4, 32], .59, 900, .9]])
        self.assertEqual(hero["starters"], [[[1036, 1036, 3144], .65, 100]])
        self.assertEqual(hero["buildStyles"], ["first", "second"])
        self.assertEqual(hero["skills"], [["E", "Q", .61, 700]])
        self.assertEqual(hero["augments"]["1058"], [[.6, 150], [.64, 50], None, None, None])

    def test_missing_tables_do_not_borrow_another_routes_starters(self):
        data = detail()
        del data["summoners"]
        del most_played(data)["starters"]
        hero = collect.champion_stats(data, CHAMPION, ITEMS)
        self.assertEqual((hero["spells"], hero["starters"]), ([], []))
        data["builds"]["filtered"]["archetypes"] = []
        self.assertEqual(collect.champion_stats(data, CHAMPION, ITEMS)["starters"], [])

    def test_invalid_counts_and_win_rates(self):
        for group in ("summoners", "starters"):
            for key, bad in (("sampleCount", 0), ("sampleCount", -1), ("sampleCount", True),
                             ("sampleCount", 1.5), ("winRate", -.1), ("winRate", 1.01),
                             ("winRate", float("nan")), ("winRate", True), ("winRate", False)):
                with self.subTest(group=group, key=key, bad=bad):
                    data = detail()
                    rows = data[group] if group == "summoners" else most_played(data)[group]
                    rows[0][key] = bad
                    with self.assertRaises(ValueError):
                        collect.champion_stats(data, CHAMPION, ITEMS)

    def test_invalid_spell_pair_or_pick_rate(self):
        for change in (dict(spells=ids(4)), dict(spells=ids(4, 4)), dict(spells=ids(4, 32, 6)),
                       dict(spells=ids("4", 32)), dict(spells=ids(4.0, 32)), dict(spells=ids(True, 4)),
                       dict(spells=ids(4, 999999)), dict(pickRate=-.01), dict(pickRate=1.01),
                       dict(pickRate=True), dict(pickRate=False)):
            with self.subTest(change=change):
                data = detail()
                data["summoners"][0].update(change)
                with self.assertRaises(ValueError):
                    collect.champion_stats(data, CHAMPION, ITEMS)

    def test_starter_ids_must_be_known_integers(self):
        for item_id in ("1036", 1036.0, True, 999999):
            with self.subTest(item_id=item_id):
                data = detail()
                most_played(data)["starters"][0]["items"] = ids(1036, item_id)
                with self.assertRaises(ValueError):
                    collect.champion_stats(data, CHAMPION, ITEMS)


class SnapshotTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.output, self.cache = Path(tmp.name) / "data", Path(tmp.name) / "cache"
        self.manifest, self.stats = self.output / "manifest.json", self.output / "stats.json"
        self.batch = BATCH.copy()
        self.index = collect.KIT + "data/versions.json"
        base = collect.KIT + BATCH["resourcePath"] + "/zh-CN/resources/"
        self.responses = {
            self.index: {"latest": BATCH["version"], "versions": [self.batch]},
            base + "champions.json": {"157": dict(name="疾风剑豪", title="亚索", riotId="Yasuo", slug="yasuo")},
            base + "augments.json": {str(i): dict(name=str(i), rarity="gold") for i in (1058, 3048, 3081)},
            base + "items.json": ITEMS,
            collect.KIT + BATCH["dataPath"] + "/stats/all/champion-details/157.json": detail(),
            LATEST: dict(schema_version=1, seq=28, patch="16.24", mode="normal",
                         path="patches/16.24/normal", snapshot_at=STAMP),
            TAG: {"157": {"3170": BONUS.copy(), "3173": dict(games=2, wins=1, win_rate=.5, low_sample=True),
                          "1058": BONUS.copy()}},
        }
        self.rehash()

    def rehash(self):
        raw = collect.encode(self.responses[TAG])
        self.responses[LATEST]["files"] = {
            "hero_augments.json": dict(size=len(raw), sha256=hashlib.sha256(raw).hexdigest())}

    def refresh(self):
        with patch.object(collect, "download", side_effect=lambda url: collect.encode(self.responses[url])) as fetch, \
                patch.object(collect.time, "sleep"):
            collect.collect(self.output, self.cache)
            return fetch

    def test_map_full_roster_and_missing_skills(self):
        rows = {str(h): {"3171": BONUS, "3172": BONUS} for h in range(1, 174)}
        rows["173"] = {"3170": BONUS}
        self.responses[TAG] = rows
        self.rehash()
        with patch.object(collect, "download", side_effect=lambda url: collect.encode(self.responses[url])):
            table = collect.pentakill_stats("16.24", rows, None)["heroes"]
            self.assertEqual(len(table), 173)
            self.assertEqual(table["173"], {"3170": [.333333, 3000, False]})
            self.assertEqual(set(table["1"]), {"3171", "3172"})
            rows["173"] = {"1058": BONUS}
            self.rehash()
            self.assertIsNone(collect.pentakill_stats("16.24", rows, None))

    def test_map_rejects_bad_metadata_or_checksum_without_stopping_regular_batch(self):
        for changes in (dict(schema_version=True), dict(schema_version=2), dict(patch="16.23"),
                        dict(mode="ranked"), dict(path="../other"), dict(seq=0), dict(seq=True),
                        dict(seq="28"), dict(snapshot_at="yesterday")):
            with self.subTest(changes=changes), patch.dict(self.responses[LATEST], changes):
                self.batch["buildTimeUnixMs"] += 1
                fetch = self.refresh()
                self.assertNotIn("pentakill", json.loads(self.stats.read_bytes()))
                self.assertEqual(fetch.call_args.args, (LATEST,))
        meta = self.responses[LATEST]["files"]["hero_augments.json"]
        for changes in (dict(size=1), dict(sha256="a" * 64)):
            with self.subTest(changes=changes), patch.dict(meta, changes):
                self.batch["buildTimeUnixMs"] += 1
                self.refresh()
                snapshot = json.loads(self.stats.read_bytes())
                self.assertNotIn("pentakill", snapshot)
                self.assertTrue(snapshot["heroes"]["157"]["augments"])

    def test_map_invalid_sample_rejected(self):
        for changes in (dict(games=0), dict(games=True), dict(wins=-1), dict(wins=3001), dict(wins=False),
                        dict(win_rate=.333334), dict(win_rate=float("nan")), dict(win_rate=True),
                        dict(low_sample=True), dict(low_sample=0)):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                collect.pentakill_rows({"157": {"3170": BONUS | changes}}, ["157"])

    def test_map_refresh_and_fallback(self):
        self.refresh()
        old = json.loads(self.stats.read_bytes())["pentakill"]
        for seq in (27, 28, 29):
            with self.subTest(seq=seq):
                self.batch["buildTimeUnixMs"] += 1
                self.responses[LATEST]["seq"] = seq
                fetch = self.refresh()
                snapshot = json.loads(self.stats.read_bytes())
                self.assertEqual(snapshot["build"], self.batch["buildTimeUnixMs"])
                self.assertEqual(snapshot["pentakill"], old)
                expected = [self.index, LATEST]
                if seq == 29:
                    expected.append(TAG.replace("v28", "v29"))
                self.assertEqual([call.args[0] for call in fetch.call_args_list], expected)
        self.batch["buildTimeUnixMs"] += 1
        self.responses[TAG.replace("v28", "v29")] = self.responses[TAG]
        self.refresh()
        self.assertEqual(json.loads(self.stats.read_bytes())["pentakill"]["seq"], 29)

    def test_map_fallback_requires_same_patch_valid_checksum_and_rows(self):
        self.refresh()
        raw = self.stats.read_bytes()
        with patch.object(collect, "download", side_effect=TimeoutError):
            self.assertIsNone(collect.pentakill_stats("16.25", ["157"], raw))
            self.assertIsNone(collect.pentakill_stats("16.24", ["157", "21"], raw))
            for change in (dict(region="KR"), dict(patch="16.23"), dict(seq=-1),
                           dict(heroes={"157": {"3170": [.9, 3, True]}}),
                           dict(heroes={"157": {"999": [.5, 2, True]}})):
                with self.subTest(change=change):
                    old = json.loads(raw)
                    old["pentakill"].update(change)
                    self.assertIsNone(collect.pentakill_stats("16.24", ["157"], collect.encode(old)))
        self.stats.write_bytes(raw + b" ")
        self.batch["buildTimeUnixMs"] += 1
        del self.responses[LATEST]
        self.refresh()
        self.assertNotIn("pentakill", json.loads(self.stats.read_bytes()))

    def test_same_batch_upgrade_catalogue_and_noop(self):
        self.assertGreaterEqual(collect.COLLECTOR_REVISION, 4)
        with patch.object(collect, "COLLECTOR_REVISION", 2):
            self.refresh()
        previous = json.loads(self.manifest.read_bytes())
        self.assertEqual(previous["publicSeq"], 2026121702)
        # Model a valid pre-upgrade snapshot, including its matching checksum.
        old = json.loads(self.stats.read_bytes())
        old["items"].pop("3153")
        old["heroes"]["157"].pop("destinyItems")
        old.pop("pentakill")
        original = collect.encode(old)
        previous.update(size=len(original), sha256=hashlib.sha256(original).hexdigest())
        self.stats.write_bytes(original)
        self.manifest.write_bytes(collect.encode(previous))
        with patch.object(collect, "COLLECTOR_REVISION", 4):
            self.refresh()
            raw = self.stats.read_bytes()
            doc, data = json.loads(self.manifest.read_bytes()), json.loads(raw)
            self.assertEqual(doc["publicSeq"], 2026121704)
            self.assertEqual(data["pentakill"], {
                "schema": 1, "source": "https://github.com/czgreat/aramhex-data", "license": "CC BY-NC 4.0",
                "region": "CN", "patch": "16.24", "seq": 28, "snapshotAt": STAMP,
                "heroes": {"157": {"3170": [.333333, 3000, False], "3173": [.5, 2, True]}},
            })
            self.assertEqual(set(data["augments"]), {"1058", "3048", "3081"})
            self.assertEqual(doc["sha256"], hashlib.sha256(raw).hexdigest())
            self.assertEqual(doc["size"], len(raw))
            self.assertEqual(data["spellNames"]["4"], "闪现")
            self.assertEqual(data["items"]["1036"], "长剑")
            self.assertEqual(data["items"]["3153"], "破败王者之刃")
            self.assertEqual(data["heroes"]["157"]["destinyItems"], [[3153, .6255, 71]])
            self.assertEqual(data["heroes"]["157"]["spells"], [[[4, 32], .59, 900, .9]])
            self.assertEqual(data["heroes"]["157"]["starters"], [[[1036, 1036, 3144], .65, 100]])
            with patch.object(collect, "metadata", side_effect=AssertionError("recollected current batch")), \
                    patch.object(collect, "write_file", side_effect=AssertionError("rewrote current batch")):
                self.refresh().assert_called_once_with(self.index)

    def test_rollback_preserves_both_files(self):
        self.refresh()
        previous = self.manifest.read_bytes(), self.stats.read_bytes()
        for change in ({"dataDate": "2026-12-16"}, {"buildTimeUnixMs": BATCH["buildTimeUnixMs"] - 1}, {}):
            with self.subTest(change=change):
                self.batch.update(BATCH | change)
                revision = collect.COLLECTOR_REVISION if change else 1
                with patch.object(collect, "COLLECTOR_REVISION", revision), self.assertRaises(ValueError):
                    self.refresh()
                self.assertEqual((self.manifest.read_bytes(), self.stats.read_bytes()), previous)

    def test_partial_coverage_keeps_missing_hero_empty(self):
        directory = collect.KIT + BATCH["resourcePath"] + "/zh-CN/resources/champions.json"
        self.responses[directory]["21"] = dict(name="赏金猎人", title="厄运小姐", riotId="MissFortune", slug="mf")
        raw = detail()
        raw["champion"]["id"] = 21
        raw.pop("summoners")
        raw["items"].pop("unfiltered")
        raw["builds"]["filtered"]["archetypes"] = []
        self.responses[collect.KIT + BATCH["dataPath"] + "/stats/all/champion-details/21.json"] = raw
        self.refresh()
        heroes = json.loads(self.stats.read_bytes())["heroes"]
        for field in ("spells", "starters", "destinyItems"):
            self.assertEqual(heroes["21"][field], [])
            self.assertTrue(heroes["157"][field])

    def test_lost_table_in_entire_new_batch_preserves_both_files(self):
        self.refresh()
        previous = self.manifest.read_bytes(), self.stats.read_bytes()
        for table, field in (("summoners", "spells"), ("starters", "starters"), ("unfiltered", "destinyItems")):
            with self.subTest(table=table):
                raw = detail()
                if table == "summoners":
                    del raw["summoners"]
                elif table == "unfiltered":
                    del raw["items"]["unfiltered"]
                else:
                    for style in raw["builds"]["filtered"]["archetypes"]:
                        del style["profiles"][0]["routes"][0]["starters"]
                self.batch.update(dataPath="data/16.24-" + table,
                                  buildTimeUnixMs=BATCH["buildTimeUnixMs"] + 1)
                url = collect.KIT + self.batch["dataPath"] + "/stats/all/champion-details/157.json"
                self.responses[url] = raw
                with self.assertRaisesRegex(ValueError, field):
                    self.refresh()
                self.assertEqual((self.manifest.read_bytes(), self.stats.read_bytes()), previous)


if __name__ == "__main__":
    unittest.main()
