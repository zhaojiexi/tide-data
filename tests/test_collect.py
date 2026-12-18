"""Offline collector checks using one synthetic ARAMKit champion and two routes."""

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
    return {
        "champion": dict(id=157, rank=1, tier="S", stats=dict(winRate=.59, sampleCount=1000, pickRate=.1)),
        "augments": {"all": [dict(id=i, winRate=.6, sampleCount=150) for i in (1058, 3048)],
                     "stages": {"1": [dict(id=1058, winRate=.64, sampleCount=50)]}},
        "augmentCombinations": [dict(augmentIds=[3048, 1058], winRate=.7, sampleCount=10)],
        "items": {"filtered": {"all": [dict(id=3032, winRate=.6, sampleCount=500)]}},
        "builds": {"filtered": {"archetypes": styles}},
        "summoners": [dict(spells=ids(4, 32), sampleCount=900, winRate=.59, pickRate=.9)],
        "skills": [dict(order="E>Q>W", winRate=.61, sampleCount=700)],
    }


def most_played(raw):
    return raw["builds"]["filtered"]["archetypes"][1]["profiles"][0]["routes"][0]


class ChampionTests(unittest.TestCase):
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
            base + "augments.json": {str(i): dict(name=str(i), rarity="gold") for i in (1058, 3048)},
            base + "items.json": ITEMS,
            collect.KIT + BATCH["dataPath"] + "/stats/all/champion-details/157.json": detail(),
        }

    def refresh(self):
        with patch.object(collect, "download", side_effect=lambda url: collect.encode(self.responses[url])), \
                patch.object(collect.time, "sleep"):
            collect.collect(self.output, self.cache)

    def test_same_batch_upgrade_catalogue_and_noop(self):
        self.assertGreaterEqual(collect.COLLECTOR_REVISION, 2)
        with patch.object(collect, "COLLECTOR_REVISION", 1):
            self.refresh()
        previous = json.loads(self.manifest.read_bytes())
        self.assertEqual(previous["publicSeq"], 2026121701)
        # Model a valid pre-upgrade snapshot, including its matching checksum.
        old = json.loads(self.stats.read_bytes())
        old.pop("spellNames", None)
        old["sources"].pop("spellNames", None)
        old["heroes"]["157"].pop("spells", None)
        old["heroes"]["157"].pop("starters", None)
        original = collect.encode(old)
        previous.update(size=len(original), sha256=hashlib.sha256(original).hexdigest())
        self.stats.write_bytes(original)
        self.manifest.write_bytes(collect.encode(previous))
        with patch.object(collect, "COLLECTOR_REVISION", 2):
            self.refresh()
            raw = self.stats.read_bytes()
            doc, data = json.loads(self.manifest.read_bytes()), json.loads(raw)
            self.assertEqual(doc["publicSeq"], 2026121702)
            self.assertEqual(doc["sha256"], hashlib.sha256(raw).hexdigest())
            self.assertEqual(doc["size"], len(raw))
            self.assertEqual(data["spellNames"]["4"], "闪现")
            self.assertEqual(data["items"]["1036"], "长剑")
            self.assertEqual(data["heroes"]["157"]["spells"], [[[4, 32], .59, 900, .9]])
            self.assertEqual(data["heroes"]["157"]["starters"], [[[1036, 1036, 3144], .65, 100]])
            with patch.object(collect, "metadata", side_effect=AssertionError("recollected current batch")), \
                    patch.object(collect, "write_file", side_effect=AssertionError("rewrote current batch")):
                self.refresh()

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
        raw["builds"]["filtered"]["archetypes"] = []
        self.responses[collect.KIT + BATCH["dataPath"] + "/stats/all/champion-details/21.json"] = raw
        self.refresh()
        heroes = json.loads(self.stats.read_bytes())["heroes"]
        for field in ("spells", "starters"):
            self.assertEqual(heroes["21"][field], [])
            self.assertTrue(heroes["157"][field])

    def test_lost_table_in_entire_new_batch_preserves_both_files(self):
        self.refresh()
        previous = self.manifest.read_bytes(), self.stats.read_bytes()
        for table in ("summoners", "starters"):
            with self.subTest(table=table):
                raw = detail()
                if table == "summoners":
                    del raw["summoners"]
                else:
                    for style in raw["builds"]["filtered"]["archetypes"]:
                        del style["profiles"][0]["routes"][0]["starters"]
                self.batch.update(dataPath="data/16.24-" + table,
                                  buildTimeUnixMs=BATCH["buildTimeUnixMs"] + 1)
                url = collect.KIT + self.batch["dataPath"] + "/stats/all/champion-details/157.json"
                self.responses[url] = raw
                field = "spells" if table == "summoners" else "starters"
                with self.assertRaisesRegex(ValueError, field):
                    self.refresh()
                self.assertEqual((self.manifest.read_bytes(), self.stats.read_bytes()), previous)


if __name__ == "__main__":
    unittest.main()
