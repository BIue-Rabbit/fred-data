"""Private, experimental FRS checkpoints. No publication or autonomous data collection.

Exclusive as_of dates: accepted historical rows precede as_of; subsequent reviewed
day batches must advance one day at a time.
The caller supplies reviewed, complete day batches in one canonical ID namespace.
A checksum is corruption detection, not authentication.
"""
from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import math
import os
import re
import stat
import tempfile
from collections import Counter, defaultdict
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from frs import DISCIPLINES
from frs_runtime import Runtime
from scoring_frs import rules_for

SCHEMA = 1
ROOT = Path(__file__).resolve().parents[2]
CAP = 64_000_000
BATCH_CAP = 4_000_000
MAX_MATCHES = 10_000
MAX_SEEN = 1_000_000
ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,159}\Z")
HEX = re.compile(r"[0-9a-f]{64}\Z")
# Refuse to load state produced by different code, even when numbers look plausible.
MODEL_FILES = ("frs_runtime.py", "frs.py", "hybrid_frs.py", "margin_frs.py",
               "scoring_frs.py", "partnership_frs.py", "context_frs.py",
               "validate_frs.py", "import_history.py")


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
                      allow_nan=False).encode("ascii")


def digest(value):
    return hashlib.sha256(encode(value)).hexdigest()


def model_hash():
    return digest({name: hashlib.sha256((ROOT / "research" / "badminton" / name).read_bytes()
                                        .replace(b"\r\n", b"\n")).hexdigest()
                   for name in MODEL_FILES})


def day(value):
    if not isinstance(value, str) or date.fromisoformat(value).isoformat() != value:
        raise ValueError("Expected ISO calendar date")
    return date.fromisoformat(value)


def integer(value, minimum=0, maximum=10**9):
    if type(value) is not int or not minimum <= value <= maximum:
        raise ValueError("Invalid integer")
    return value


def token(value):
    if not isinstance(value, str) or not ID.fullmatch(value):
        raise ValueError("Invalid canonical identifier")
    return value


def side(value, discipline):
    n = 1 if discipline in ("MS", "WS") else 2
    if not isinstance(value, (tuple, list)) or len(value) != n:
        raise ValueError("Invalid side size")
    result = tuple(sorted(token(v) for v in value))
    if len(set(result)) != n:
        raise ValueError("Repeated partner")
    return result


def finite(value):
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError("Invalid model number")
    return float(value)


def obs_key(value, discipline, mode, chemistry):
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        raise ValueError("Invalid component key")
    kind, who = value
    if mode == "individual" and kind == "player":
        return kind, token(who)
    if (kind == "pair" and mode != "individual") or (kind == "chem" and mode == "individual" and chemistry):
        return kind, side(who, discipline)
    raise ValueError("Invalid component kind")


def pack_runtime(runtime):
    result = []
    for state, last, pairs, players in runtime.states:
        result.append({
            "components": [[k[0], k[1], mu, variance, last[k]]
                           for k, (mu, variance) in sorted(state.items())],
            "pairs": [[s, n] for s, n in sorted(pairs.items())],
            "players": [[p, n] for p, n in sorted(players.items())],
        })
    return result


def restore_runtime(packed, discipline, as_of):
    r = Runtime([], discipline, as_of)
    if not isinstance(packed, list) or len(packed) != len(r.specs):
        raise ValueError("Wrong number of model components")
    restored = []
    for spec, m in zip(r.specs, packed):
        mode, _, chemistry, _ = spec
        if not isinstance(m, dict) or set(m) != {"components", "pairs", "players"}:
            raise ValueError("Invalid runtime checkpoint")
        counts = {}
        for team, count in m["pairs"]:
            team = side(team, discipline)
            if team in counts:
                raise ValueError("Duplicate pair state")
            counts[team] = integer(count, 1)
        individuals = {}
        for pid, count in m["players"]:
            pid = token(pid)
            if pid in individuals:
                raise ValueError("Duplicate player state")
            individuals[pid] = integer(count, 1)
        expected = Counter()
        for team, count in counts.items():
            for pid in team:
                expected[pid] += count
        if individuals != dict(expected):
            raise ValueError("Inconsistent pair and player counts")
        states = {}
        last = {}
        for kind, who, mu, variance, observed in m["components"]:
            key = obs_key((kind, who), discipline, mode, chemistry)
            if key in states:
                raise ValueError("Duplicate component state")
            mu, variance = finite(mu), finite(variance)
            cap = chemistry**2 if kind == "chem" else 350.**2
            if not 0 < variance <= cap or abs(mu) > 1e6:
                raise ValueError("Invalid component rating or variance")
            states[key] = (mu, variance)
            last[key] = integer(observed, 1, r.t-1)
        if mode == "individual":
            wanted = {("player", p) for p in individuals}
            if chemistry:
                wanted |= {("chem", team) for team in counts}
        else:
            wanted = {("pair", team) for team in counts}
        if set(states) != wanted:
            raise ValueError("Component and match counts disagree")
        if restored and (counts != restored[0][2] or individuals != restored[0][3]):
            raise ValueError("Ensemble experience counts disagree")
        restored.append((states, last, counts, individuals))
    r.states = restored
    return r


def snapshot(runtimes, basis, provenance):
    if not runtimes:
        raise ValueError("No runtimes")
    as_of = next(iter(runtimes.values())).as_of
    if any(r.as_of != as_of for r in runtimes.values()):
        raise ValueError("Differing as_of dates")
    return {
        "schema": SCHEMA, "model": model_hash(), "basis": basis,
        "as_of": as_of, "provenance": provenance,
        "runtimes": {d: pack_runtime(r) for d, r in runtimes.items()},
        "seen": [], "last_batch": None, "updated_matches": 0, "updated_days": 0,
    }


def restore(state):
    if not isinstance(state, dict) or set(state) != {
        "schema", "model", "basis", "as_of", "provenance", "runtimes",
        "seen", "last_batch", "updated_matches", "updated_days"
    } or type(state["schema"]) is not int or state["schema"] != SCHEMA or state["model"] != model_hash():
        raise ValueError("Incompatible checkpoint; do not silently migrate")
    if state["basis"] not in ("licensed_singles", "cold_shadow"):
        raise ValueError("Unrecognised checkpoint basis")
    day(state["as_of"])
    if not isinstance(state["provenance"], dict):
        raise ValueError("Missing checkpoint provenance")
    models = state["runtimes"]
    expected = {"MS", "WS"} if state["basis"] == "licensed_singles" else set(DISCIPLINES)
    if not isinstance(models, dict) or set(models) != expected:
        raise ValueError("Checkpoint discipline coverage changed")
    seen = state["seen"]
    if not isinstance(seen, list) or len(seen) > MAX_SEEN or any(
        not isinstance(s, str) or not HEX.fullmatch(s) for s in seen
    ) or seen != sorted(set(seen)):
        raise ValueError("Invalid deduplication index")
    if integer(state["updated_matches"], 0, MAX_SEEN) != len(seen):
        raise ValueError("Inconsistent update count")
    n = integer(state["updated_days"])
    prev = state["last_batch"]
    if n == 0:
        if prev is not None or seen:
            raise ValueError("Unexpected update metadata")
    elif not isinstance(prev, dict) or set(prev) != {"date", "digest", "source"} or (
        day(prev["date"]) + timedelta(days=1) != day(state["as_of"])
        or not isinstance(prev["digest"], str) or not HEX.fullmatch(prev["digest"])
        or not isinstance(prev["source"], str) or not 1 <= len(prev["source"]) <= 200
    ):
        raise ValueError("Invalid last batch metadata")
    return {d: restore_runtime(v, d, state["as_of"]) for d, v in models.items()}


def read_json(path, cap):
    def pairs(items):
        out = {}
        for k, v in items:
            if k in out:
                raise ValueError("Duplicate JSON key")
            out[k] = v
        return out
    def invalid(_):
        raise ValueError("Nonfinite JSON number")
    with path.open("rb") as f:
        data = f.read(cap + 1)
    if len(data) > cap:
        raise ValueError("JSON exceeds size cap")
    return json.loads(data, object_pairs_hook=pairs, parse_constant=invalid)


def private_path(path):
    # The operational checkpoint is intentionally excluded from the public repo.
    path = path.expanduser()
    if path.is_symlink():
        raise ValueError("Checkpoint may not be a symlink")
    path = path.resolve()
    if path == ROOT or ROOT in path.parents or any((p / ".git").exists() for p in path.parents):
        raise ValueError("Checkpoint must live outside repositories")
    if not path.parent.is_dir():
        raise ValueError("Create a private local checkpoint directory first")
    return path


@contextmanager
def locked(path):
    lock = path.with_name(path.name + ".lock")
    fd = os.open(lock, os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0), 0o600)
    try:
        os.fchmod(fd, 0o600)
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
    finally:
        os.close(fd)


def load(path):
    if path.is_symlink() or not stat.S_ISREG(path.stat().st_mode) or path.stat().st_mode & 0o077:
        raise ValueError("Checkpoint must be a private (0600) regular file")
    envelope = read_json(path, CAP)
    if not isinstance(envelope, dict) or set(envelope) != {"digest", "state"} or (
        envelope["digest"] != digest(envelope["state"])
    ):
        raise ValueError("Checkpoint checksum mismatch")
    state = envelope["state"]
    restore(state)
    return state


def save(path, state):
    restore(state)
    data = encode({"digest": digest(state), "state": state}) + b"\n"
    if len(data) > CAP:
        raise ValueError("Checkpoint too large")
    fd, tmp = tempfile.mkstemp(prefix=".frs-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        # Verify written bytes before replacing the old model state.
        if Path(tmp).read_bytes() != data:
            raise OSError("Temporary checkpoint readback mismatch")
        os.replace(tmp, path)
        dfd = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(dfd)
        finally:
            os.close(dfd)
    finally:
        Path(tmp).unlink(missing_ok=True)


def normalized_batch(batch, allowed, today):
    if not isinstance(batch, dict) or set(batch) != {
        "schema", "date", "source", "complete", "identity_verified", "matches"
    } or type(batch["schema"]) is not int or batch["schema"] != 1 or batch["complete"] is not True or batch["identity_verified"] is not True:
        raise ValueError("A reviewed complete day with verified identities is required")
    when = day(batch["date"])
    if when >= today:
        raise ValueError("Current or future day cannot be finalised")
    source = batch["source"]
    if not isinstance(source, str) or not 1 <= len(source) <= 200 or not source.strip():
        raise ValueError("Missing source/provenance")
    matches = batch["matches"]
    if not isinstance(matches, list) or len(matches) > MAX_MATCHES:
        raise ValueError("Invalid daily match list")
    unique = {}
    fixtures = {}
    for m in matches:
        if not isinstance(m, dict) or set(m) != {
            "id", "discipline", "a", "b", "winner", "games", "event", "round"
        }:
            raise ValueError("Unexpected match fields")
        mid = token(m["id"])
        d = m["discipline"]
        if d not in allowed:
            raise ValueError("Uninitialised discipline")
        a, b = side(m["a"], d), side(m["b"], d)
        if set(a) & set(b):
            raise ValueError("Overlapping sides")
        winner = integer(m["winner"], 1, 2)
        event, rnd = token(m["event"]), token(m["round"])
        games = m["games"]
        if not isinstance(games, list) or len(games) not in (2, 3):
            raise ValueError("Expected completed standard match score")
        wins = [0, 0]
        scores = []
        for game in games:
            if not isinstance(game, list) or len(game) != 2:
                raise ValueError("Invalid game score")
            x, y = (integer(g, 0, 30) for g in game)
            if max(wins) == 2 or x == y:
                raise ValueError("Invalid or truncated standard game")
            wins[int(y > x)] += 1
            scores.append((x, y))
        if rules_for(scores, when) is None:
            raise ValueError("Invalid or truncated standard game")
        if wins[winner-1] != 2:
            raise ValueError("Score and recorded winner disagree")
        if a > b:
            a, b = b, a
            winner = 3-winner
            scores = [(y, x) for x, y in scores]
        q = tuple(map(sum, zip(*scores)))
        row = (d, a, b, int(winner == 1), tuple(scores), event, rnd, q)
        if mid in unique:
            if unique[mid] != row:
                raise ValueError("Conflicting match ID within day")
            continue
        fixture = (d, a, b, event, rnd)
        if fixture in fixtures:
            # Distinct IDs for an identical scheduled fixture require review;
            # otherwise the cross-day deduplication index would be incomplete.
            raise ValueError("Possible duplicate fixture; review source IDs")
        fixtures[fixture] = mid
        unique[mid] = row
    ordered = sorted(unique.items())
    signature = digest([batch["date"], source, ordered])
    # Store only nonreversible duplicate keys, not raw match records.
    ids = {digest(["canonical-match", mid]) for mid in unique}
    rows = defaultdict(list)
    for _, (d, a, b, y, _, _, _, q) in ordered:
        rows[d].append((a, b, y, q, q[0]/sum(q)))
    return signature, ids, rows


def update(state, batch, today=None):
    today = today or datetime.now(timezone.utc).date()
    runtimes = restore(state)
    sig, ids, rows = normalized_batch(batch, set(runtimes), today)
    prev = state["last_batch"]
    if prev and prev["date"] == batch["date"]:
        if prev["digest"] != sig:
            raise ValueError("Changed already-applied day; restore previous checkpoint and review")
        return state, False
    if batch["date"] != state["as_of"]:
        raise ValueError("Nonconsecutive day; no silent gap or historical rewrite")
    seen = set(state["seen"])
    if seen & ids:
        raise ValueError("Match ID already processed on an earlier day")
    if len(seen) + len(ids) > MAX_SEEN:
        raise ValueError("Deduplication index cap reached; migration required")
    for d, runtime in runtimes.items():
        runtime.advance_day(batch["date"], rows.get(d, []))
    result = {**state, "as_of": next(iter(runtimes.values())).as_of,
              "runtimes": {d: pack_runtime(r) for d, r in runtimes.items()},
              "seen": sorted(seen | ids), "updated_matches": len(seen | ids),
              "updated_days": state["updated_days"] + 1,
              "last_batch": {"date": batch["date"], "digest": sig, "source": batch["source"]}}
    restore(result)
    return result, True


def shadow(as_of):
    day(as_of)
    return snapshot({d: Runtime([], d, as_of) for d in DISCIPLINES},
                    "cold_shadow", {"note": "Unseeded experimental model; never a current ranking"})


def seed_licensed(accepted, provenance, audit, end):
    """Build the private seed from already validated licensed records."""
    by_disc = {d: defaultdict(list) for d in ("MS", "WS")}
    if not accepted:
        raise ValueError("No accepted historical matches")
    for date_s, d, a, b, y, q, *_ in accepted:
        if day(date_s) >= day(end):
            raise ValueError("Historical row reaches exclusive cutoff")
        a, b = token("dv:" + a), token("dv:" + b)
        by_disc[d][date_s].append(((a,), (b,), y, q, q[0]/sum(q) if q else None))
    runtimes = {}
    for d, groups in by_disc.items():
        if not groups:
            raise ValueError("Missing historical discipline")
        print(d, "initialising frozen model", len(groups), "days", flush=True)
        runtimes[d] = Runtime(sorted(groups.items()), d, end)
    return snapshot(runtimes, "licensed_singles", {"source": provenance, "audit": audit})


def licensed_bootstrap():
    """Only singles, with exactly the previously audited pinned research adapter.

    Expensive one-time replay, not part of CI. No raw file or trace persists.
    Historical identifiers use a distinct dv: namespace; cross-source merging
    requires a reviewed canonical ID mapping. No age/calibration promotion.
    """
    from frs_licensed import fetch_dataset, inspect_books, detect, records, END
    with tempfile.TemporaryDirectory(prefix="fred-licensed-seed-") as directory:
        work = Path(directory)
        provenance = fetch_dataset(work)
        books = inspect_books(work)
        docs = "\n".join((work / n).read_text(encoding="utf-8-sig", errors="replace")
                         for n in ("README.txt", "codebook.csv"))
        m = detect(books["matches.xlsx"].columns, books["players.xlsx"].columns, docs)
        if not m.get("score_format"):
            raise ValueError("Pinned score classification missing")
        accepted, audit = records(books["matches.xlsx"], books["players.xlsx"], m)
        if min(audit["MS"], audit["WS"]) < 1000 or len(accepted)/len(books["matches.xlsx"]) < .75:
            raise ValueError("Historical coverage gate failed")
        # Provenance and aggregates only, aside from private latent rating state.
        return seed_licensed(accepted, provenance, audit, END)


def summary(state):
    return {"basis": state["basis"], "as_of_exclusive": state["as_of"],
            "covered_disciplines": sorted(state["runtimes"]),
            "updated_days": state["updated_days"],
            "updated_matches": state["updated_matches"],
            "publishable": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state", type=Path, required=True)
    sub = parser.add_subparsers(dest="command", required=True)
    sh = sub.add_parser("init-shadow")
    sh.add_argument("--as-of", required=True)
    sub.add_parser("bootstrap-licensed")
    up = sub.add_parser("apply")
    up.add_argument("batch", type=Path)
    sub.add_parser("status")
    args = parser.parse_args()
    path = private_path(args.state)
    with locked(path):
        if args.command in ("init-shadow", "bootstrap-licensed"):
            if path.exists():
                raise ValueError("Checkpoint already exists; choose a fresh path")
            state = shadow(args.as_of) if args.command == "init-shadow" else licensed_bootstrap()
            save(path, state)
        else:
            state = load(path)
            if args.command == "apply":
                state, changed = update(state, read_json(args.batch, BATCH_CAP))
                if changed:
                    save(path, state)
                print("Updated" if changed else "Identical day already applied")
        print(json.dumps(summary(state), sort_keys=True))


if __name__ == "__main__":
    main()
