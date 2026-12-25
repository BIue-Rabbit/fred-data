"""One free results request; aggregate schema/coverage diagnostics only.

No raw API rows, model changes, persistent result archive, odds, or public feed.
The live shape must be established before creating an identity/coverage adapter.
"""
import argparse
import json
import os
import re
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from urllib.error import HTTPError, URLError
from urllib.request import Request, build_opener, HTTPRedirectHandler

from frs import DISCIPLINES
from scoring_frs import rules_for

URL = "https://api.badmintonapi.com/v1/results/yesterday"
CAP = 4_000_000


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise ValueError("Unexpected API redirect")


def has_id(v, prefix):
    return isinstance(v, str) and re.fullmatch(prefix + r"_[A-Za-z0-9_-]{1,120}", v) is not None


def players(s, n):
    if not isinstance(s, dict) or not isinstance(s.get("players"), list) or len(s["players"]) != n:
        return None
    ids = []
    for p in s["players"]:
        if not isinstance(p, dict):
            return None
        candidates = [p.get("id"), p.get("player_id")]
        if isinstance(p.get("player"), dict):
            candidates.append(p["player"].get("id"))
        found = {i for i in candidates if has_id(i, "pl")}
        if len(found) != 1:
            return None
        ids.append(found.pop())
    return ids if len(ids) == len(set(ids)) else None


def score_ok(row, when):
    games, winner = row.get("games"), row.get("winner")
    if type(winner) is not int or winner not in (1, 2):
        return False
    if not isinstance(games, list) or len(games) not in (2, 3):
        return False
    wins = [0, 0]
    for g in games:
        if not isinstance(g, list) or len(g) != 2 or any(type(v) is not int for v in g):
            return False
        a, b = g
        if max(wins) == 2 or a == b:
            return False
        wins[int(b > a)] += 1
    if rules_for(games, when) is None:
        return False
    sets = row.get("sets")
    if sets is not None and (not isinstance(sets, list) or len(sets) != 2
                            or any(type(x) is not int for x in sets) or sets != wins):
        return False
    return wins[winner-1] == 2


def audit(payload, requested):
    if not isinstance(payload, dict) or "error" in payload or not isinstance(payload.get("data"), list) or not isinstance(payload.get("meta"), dict):
        raise ValueError("Unrecognised success envelope")
    rows, meta = payload["data"], payload["meta"]
    if len(rows) > 10_000:
        raise ValueError("Response row cap exceeded")
    count = meta.get("count")
    count_ok = type(count) is int and count == len(rows)
    total = meta.get("total")
    pagination_ok = (
        type(total) is int and total == len(rows) and meta.get("next_cursor") is None
        and type(meta.get("page")) is int and meta["page"] == 1
        and type(meta.get("total_pages")) is int and meta["total_pages"] in (0, 1)
    )
    reported_day = meta.get("date")
    if reported_day is not None and reported_day != requested:
        raise ValueError("Response date conflicts with requested UTC day")
    counts = Counter()
    shapes = Counter()
    # Report type/field-presence counts only, never raw values or player names.
    def kind(v):
        return {dict: "object", list: "list", str: "string", int: "integer",
                bool: "boolean", type(None): "null"}.get(type(v), "other")
    seen = set()
    for row in rows:
        if not isinstance(row, dict):
            counts["non_object"] += 1
            continue
        for name in ("id", "winner", "sets", "games", "round", "match", "start", "tournament"):
            shapes[name + ":" + kind(row.get(name))] += 1
        for label in ("side1", "side2"):
            obj = row.get(label)
            shapes[label + ":" + kind(obj)] += 1
            if isinstance(obj, dict):
                items = obj.get("players")
                shapes[label + ".players:" + kind(items)] += 1
                if isinstance(items, list):
                    for player in items:
                        shapes["player:" + kind(player)] += 1
                        if isinstance(player, dict):
                            for name in ("id", "player_id", "player"):
                                shapes["player." + name + ":" + kind(player.get(name))] += 1
        d = row.get("discipline")
        if not isinstance(d, str) or d not in DISCIPLINES:
            counts["unknown_discipline"] += 1
            continue
        counts[d] += 1
        if row.get("status") != "finished":
            counts["not_finished"] += 1
            continue
        counts["finished"] += 1
        mid = row.get("id")
        if not has_id(mid, "ev"):
            counts["no_documented_event_id"] += 1
            continue
        if mid in seen:
            counts["duplicate_event_id"] += 1
            continue
        seen.add(mid)
        n = 1 if d in ("MS", "WS") else 2
        a, b = players(row.get("side1"), n), players(row.get("side2"), n)
        if not a or not b or set(a) & set(b):
            counts["unresolved_side_ids"] += 1
            continue
        counts["stable_side_ids"] += 1
        tournament = row.get("tournament")
        if not isinstance(tournament, dict) or not has_id(tournament.get("id"), "tr"):
            counts["missing_tournament_id"] += 1
            continue
        if not score_ok(row, date.fromisoformat(requested)):
            counts["unverified_score_or_winner"] += 1
            continue
        counts["standard_score_candidate"] += 1
        if has_id(row.get("match"), "mt"):
            counts["linked_draw_match"] += 1
        if isinstance(row.get("round"), str) and row["round"].strip():
            counts["round_string_present"] += 1
    return {"requested_utc_day": requested, "rows": len(rows),
            "meta_count_verified": count_ok, "meta_date_verified": reported_day == requested,
            "single_page_verified": pagination_ok,
            "counts": dict(counts), "shape_counts": dict(shapes),
            "status": "empty_response" if not rows else "schema_observed",
            "model_update_allowed": False,
            "reason": "No verified cross-source identity mapping or completeness; aggregate audit only"}


def fetch(key):
    request = Request(URL, headers={"Authorization": "Bearer " + key,
                                   "Accept": "application/json",
                                   "User-Agent": "FredResearch/1.0"})
    before = datetime.now(timezone.utc).date()
    with build_opener(NoRedirect()).open(request, timeout=30) as f:
        body = f.read(CAP + 1)
    if len(body) > CAP:
        raise ValueError("API response too large")
    if datetime.now(timezone.utc).date() != before:
        raise ValueError("UTC rollover during request; retry on a stable day")
    return audit(json.loads(body), (before-timedelta(days=1)).isoformat())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    key = os.environ.get("BADMINTON_API_KEY")
    if not key:
        print(json.dumps({"status": "missing_key", "model_update_allowed": False}))
        return 2
    try:
        print(json.dumps(fetch(key), sort_keys=True))
    except HTTPError as e:
        print(json.dumps({"status": "http_error", "code": e.code, "model_update_allowed": False}))
        return 2
    except (URLError, OSError, ValueError, TypeError) as e:
        # Never echo URLs, headers, response body or exception contents.
        print(json.dumps({"status": "request_or_schema_failure", "kind": type(e).__name__,
                          "model_update_allowed": False}))
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
