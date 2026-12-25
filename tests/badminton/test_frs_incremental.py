import copy
import json
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from frs import DISCIPLINES
from frs_runtime import Runtime
from frs_incremental import (load, save, shadow, update, snapshot, restore,
                             pack_runtime, normalized_batch, private_path, locked, digest, seed_licensed)
from frs_api_audit import audit

D1, D2 = "2024-01-01", "2024-01-02"
TODAY = date(2024, 1, 4)


def fixture(d="MS", tag="1", winner=1, teams=None):
    n = 1 if d in ("MS", "WS") else 2
    a, b = teams or (["p1", "p2"][:n], ["p3", "p4"][:n])
    games = [[21, 17], [18, 21], [21, 16]]
    if winner == 2:
        games = [g[::-1] for g in games]
    return {"id": d+tag, "discipline": d, "a": a, "b": b, "winner": winner,
            "games": games, "event": "event", "round": "r"+tag}


def batch(day=D1, matches=None):
    return {"schema": 1, "date": day, "source": "fixture",
            "complete": True, "identity_verified": True,
            "matches": matches if matches is not None else [fixture()]}


class IncrementalTests(unittest.TestCase):
    def test_exact_parity_resume_all_disciplines(self):
        day1, day2 = [], []
        for d in DISCIPLINES:
            day1.extend([fixture(d), fixture(d, "2", 2)])
            n = 1 if d in ("MS", "WS") else 2
            teams = (["p3", "p2"][:n], ["p5", "p6"][:n])
            day2.extend([fixture(d, "3", 1, teams), fixture(d, "4", 2)])
        b1, b2 = batch(matches=day1), batch(D2, day2)
        _, _, rows1 = normalized_batch(b1, DISCIPLINES, TODAY)
        _, _, rows2 = normalized_batch(b2, DISCIPLINES, TODAY)
        before = shadow(D1)
        first, changed = update(before, b1, TODAY)
        self.assertTrue(changed)
        self.assertEqual(before["updated_matches"], 0)
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)/"test.json"
            save(p, first)
            first = load(p)
            after, _ = update(first, b2, TODAY)
            save(p, after)
            after = load(p)
            resumed = restore(after)
        for d in DISCIPLINES:
            direct = Runtime([(D1, rows1[d]), (D2, rows2[d])], d, "2024-01-03")
            self.assertEqual(pack_runtime(resumed[d]), pack_runtime(direct))
            for a, b, _, _, _ in rows2[d]:
                self.assertAlmostEqual(resumed[d].probability(a, b), direct.probability(a, b), places=14)
                self.assertAlmostEqual(resumed[d].probability(a, b)+resumed[d].probability(b, a), 1, places=14)

    def test_same_day_order_and_duplicate(self):
        b = batch(matches=[fixture(), fixture(tag="2"), fixture()])
        state, _ = update(shadow(D1), b, TODAY)
        self.assertEqual(state["updated_matches"], 2)
        again, changed = update(state, batch(matches=list(reversed(b["matches"]))), TODAY)
        self.assertIs(again, state)
        self.assertFalse(changed)
        with self.assertRaises(ValueError):
            update(state, batch(matches=[fixture(winner=2), fixture(tag="2")]), TODAY)

    def test_reverse_orientation(self):
        m = fixture()
        opposite = copy.deepcopy(m)
        opposite["a"], opposite["b"] = opposite["b"], opposite["a"]
        opposite["winner"] = 2
        opposite["games"] = [g[::-1] for g in opposite["games"]]
        a, _ = update(shadow(D1), batch(matches=[m]), TODAY)
        b, _ = update(shadow(D1), batch(matches=[opposite]), TODAY)
        self.assertEqual(a, b)

    def test_gaps_old_future_and_empty(self):
        s = shadow(D1)
        for d in (D2, "2023-12-31", "2024-01-04", "2024-01-05"):
            with self.assertRaises(ValueError):
                update(s, batch(d), TODAY)
        s, _ = update(s, batch(matches=[]), TODAY)
        self.assertEqual(s["as_of"], D2)
        self.assertEqual(s["updated_matches"], 0)
        self.assertEqual(s["updated_days"], 1)
        x, _ = update(s, batch(D2), TODAY)
        self.assertEqual(x["updated_matches"], 1)

    def test_duplicate_across_days(self):
        s, _ = update(shadow(D1), batch(), TODAY)
        with self.assertRaises(ValueError):
            update(s, batch(D2), TODAY)

    def test_fifteen_point_matches_count_from_january_2027(self):
        new = {**fixture(), "games": [[15, 12], [13, 15], [21, 20]]}
        old = fixture()
        mixed = {**fixture(), "games": [[15, 12], [21, 10]]}
        run = lambda m, d: normalized_batch(batch(d, [m]), {"MS"}, date(2027, 2, 1))
        run(new, "2027-01-04"); run(old, "2027-01-04"); run(old, "2027-01-03")
        for match, when in ((new, "2027-01-03"), (mixed, "2027-01-05")):
            with self.assertRaises(ValueError):
                run(match, when)

    def test_invalid_rows_and_attestations(self):
        variants = [
            {"winner": True}, {"winner": 2}, {"games": [[21, 17], [5, 3]]},
            {"games": [[21, 17], [21, 19], [21, 13]]},
            {"games": [[21, 20], [21, 10]]}, {"games": [[21, 17], [21, False]]},
            {"a": ["p3"]}, {"a": ["p1", "p1"]},
            {"id": ""}, {"discipline": "unknown"}, {"round": ""},
        ]
        for change in variants:
            with self.subTest(change=change), self.assertRaises(ValueError):
                update(shadow(D1), batch(matches=[{**fixture(), **change}]), TODAY)
        for field in ("complete", "identity_verified"):
            b = batch()
            b[field] = False
            with self.assertRaises(ValueError):
                update(shadow(D1), b, TODAY)
        with self.assertRaises(ValueError):
            update(shadow(D1), batch(matches=[fixture(), {**fixture(), "id": "different"}]), TODAY)
        with self.assertRaises(ValueError):
            update(shadow(D1), batch(matches=[fixture(), fixture(winner=2)]), TODAY)

    def test_historical_seed_and_discipline_guard(self):
        old = Runtime([("2023-12-31", [(("dv:1",), ("dv:2",), 1, (42, 30), 42/72)])], "MS", D1)
        s = snapshot({"MS": old, "WS": Runtime([], "WS", D1)}, "licensed_singles", {"fixture": True})
        with self.assertRaises(ValueError):
            update(s, batch(matches=[fixture("WD")]), TODAY)
        restored = restore(s)
        self.assertEqual(restored["MS"].states, old.states)

    def test_seed_namespace_and_cutoff(self):
        records = [("2023-12-31", d, "1", "2", 1, (42, 30), None, None)
                   for d in ("MS", "WS")]
        seed = seed_licensed(records, {"fixture": True}, {"MS": 1, "WS": 1}, D1)
        for d in ("MS", "WS"):
            direct = Runtime([("2023-12-31", [(("dv:1",), ("dv:2",), 1, (42, 30), 42/72)])], d, D1)
            self.assertEqual(restore(seed)[d].states, direct.states)
        with self.assertRaises(ValueError):
            seed_licensed([(D1, *records[0][1:]), records[1]], {}, {}, D1)

    def test_atomic_save_and_corruption(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)/"state.json"
            before = shadow(D1)
            save(p, before)
            original = p.read_bytes()
            self.assertEqual(p.stat().st_mode & 0o777, 0o600)
            after, _ = update(before, batch(), TODAY)
            with patch("frs_incremental.os.replace", side_effect=OSError("simulated failure")):
                with self.assertRaises(OSError):
                    save(p, after)
            self.assertEqual(p.read_bytes(), original)
            self.assertEqual(load(p), json.loads(json.dumps(before)))
            corrupt = json.loads(original)
            corrupt["state"]["as_of"] = D2
            p.write_text(json.dumps(corrupt))
            with self.assertRaises(ValueError):
                load(p)
            malformed = copy.deepcopy(after)
            malformed["runtimes"]["MS"][0]["components"][0][3] = 0
            p.write_bytes(json.dumps({"digest": digest(malformed), "state": malformed}).encode())
            with self.assertRaises(ValueError):
                load(p)

    def test_lock_and_model_guard(self):
        with tempfile.TemporaryDirectory() as td:
            p = private_path(Path(td)/"state.json")
            with locked(p):
                with self.assertRaises(BlockingIOError):
                    with locked(p):
                        pass
        s = shadow(D1)
        s["model"] = "0"*64
        with self.assertRaises(ValueError):
            restore(s)

    def test_api_audit(self):
        row = {"id": "ev_a", "match": "mt_a", "discipline": "MS",
               "status": "finished", "side1": {"players": [{"id": "pl_a"}]},
               "side2": {"players": [{"player": {"id": "pl_b"}}]},
               "tournament": {"id": "tr_a"}, "winner": 1, "sets": [2, 0],
               "games": [[21, 16], [21, 17]]}
        meta = {"date": D1, "count": 1, "total": 1, "page": 1, "total_pages": 1,
                "next_cursor": None}
        result = audit({"data": [row], "meta": meta}, D1)
        self.assertEqual(result["counts"]["standard_score_candidate"], 1)
        self.assertFalse(result["model_update_allowed"])
        self.assertNotIn("pl_a", json.dumps(result))
        result = audit({"data": [row], "meta": {**meta, "total": 2}}, D1)
        self.assertFalse(result["single_page_verified"])
        result = audit({"data": [{**row, "winner": {"id": "pl_a"}}], "meta": meta}, D1)
        self.assertEqual(result["counts"]["unverified_score_or_winner"], 1)
        result = audit({"data": [], "meta": {"count": 0}}, D1)
        self.assertEqual(result["status"], "empty_response")
        self.assertFalse(result["model_update_allowed"])
        with self.assertRaises(ValueError):
            audit({"data": [], "meta": {"date": D2}}, D1)
        with self.assertRaises(ValueError):
            audit({"error": {}}, D1)


if __name__ == "__main__":
    unittest.main()
