# <img src="docs/fred.png" width="32" height="32" alt=""> Fred

Fred is a red panda who lives on a little green screen and follows chess and badminton. One of my favourite bits of code is the bit that lets him keep his place in a book.

I wanted it to feel as though I’d interrupted him. If you leave him reading, go and check a result and come back a few seconds later, he can pick up where he left off.

The screen belongs to an M5Stack Core2. There’s a website too, for the things you’d rather have a bit more room for, like playing through a game of chess. This is the part of Fred that follows the tournaments.

## What counts as a result?

A chess broadcast can have a perfectly good table of standings and still be missing half the tournament. Sometimes it only covers the first thirty boards. Fred checks [which boards he’s looking at](scripts/fred_public/discovery.py) before he trusts the table.

Badminton raised a different question. How much more should you learn from a 21–10, 21–15 win than from two games that went to deuce? The [Fred Rating System](docs/FRS.md) is my attempt at an answer. It takes account of who played, how close the match was and how much evidence there is for each player or pair. The world rankings Fred reports come from elsewhere.

There’s a similar wrinkle in [the chess puzzles](research/chess/chess_mistake_puzzles.py). Finding one good move is easy enough for an engine. The interesting bit is deciding whether it would be fair to mark your move wrong.

The device keeps a copy of the last results it could verify. If a source goes quiet, the old results keep their dates. The [offline tests](tests/feed) put Fred through six fairly dreadful weeks of imaginary tournaments to check this.

[How the feed works](docs/FRED_BACKEND.md) · [Sources and credits](docs/FRED_BACKEND.md#sources-and-credits)
