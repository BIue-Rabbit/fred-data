# How the feed works

Imagine you open a tournament page and find an empty table. Perhaps play hasn’t started. Perhaps the organiser has moved the results to another page. Either way, it would be a pity to throw away yesterday’s results on the strength of it.

Fred keeps the last result he could verify, along with its date. He records the time he last looked separately. You can see the difference in [the source checks](../sports_health.json).

## From a tournament to a small screen

The [calendar](../calendar.json) has room for a whole season. The [short version](../fred.json) has room for three chess events and four badminton events at a time. Both carry the same calendar revision. A change to the selection can advance that number even when no tournament has moved. Checking the same dates again leaves it alone.

The [chess tables](../chess.json) come from selected professional broadcasts. A broadcast group might contain the women’s event, a knockout and several separate sets of boards from the open event. The [collector](../scripts/fred_public/discovery.py) checks the group and its members before the [standings code](../scripts/fred_public/standings.py) decides which tables it can use. It never pieces together a leaderboard from incomplete boards.

The [world rankings](../badminton_rankings.json) and [recent finals](../badminton_recent.json) cover all five badminton disciplines. A new singles final says nothing about who won the doubles. Each discipline keeps its own most recent complete score. A walkover or retirement doesn’t supply one.

The device reads those four smaller files. The server also reads the full calendar and the source checks. The [hand-checked dates](../manual_events.json) are an input to the calendar.

## When the sources disagree

Chess, badminton and the calendar have separate schedules. Each starts from the same six published files. The [checks](../scripts/fred_public/integrity.py) compare dates, event identities, revisions and scores across the set. If anything has changed, the [publisher](../scripts/fred_public/publish.sh) saves the result in one commit. An older job can’t overwrite a newer one.

The [test season](../tests/feed/season.py) runs through New Year with two imaginary sports sites. Pages change shape, rankings arrive late and connections drop. One useful test is whether the badminton results can still come through while the chess site is down.

## Sources and credits

[Badmintok](https://badmintok.my/about) compiles tournament results and [BWF world rankings](https://badmintok.my/rankings). Its tables are available under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Fred selects rows, simplifies names for display, rearranges score columns and writes short summaries. The results retain their source links.

[Lichess broadcasts](https://lichess.org/broadcast) supply chess standings through the [broadcast API](https://lichess.org/api#tag/Broadcasts). Dates and reported finals also come from the [BWF World Tour](https://bwfworldtour.bwfbadminton.com/), [FIDE](https://www.fide.com/) and tournament organisers. Individual entries link to their sources.

The chess experiments use public games and puzzles from the [Lichess database](https://database.lichess.org/) (CC0) and [Stockfish](https://stockfishchess.org/). The badminton studies credit their [match history](FRS.md#historical-data-and-experimental-protocol) and [additional datasets](FRS_RESEARCH.md#data-sources). The Fred Rating System estimates playing strength independently of the official rankings.

Fred is an independent personal project, unaffiliated with the organisations above. Their data retain their respective terms. No licence is granted for the code or artwork.
