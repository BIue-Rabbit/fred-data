# Fred's sports data

Public professional chess and badminton results, rankings and dates, collected automatically. Fred, a small pixel red panda, reads them on his device and website.

There are no accounts, private games or predictions here.

## The files Fred reads

| File | What it holds |
| --- | --- |
| [fred.json](fred.json) | Upcoming events, badminton headlines and a short chess table |
| [chess.json](chess.json) | Standings for followed chess events |
| [badminton_rankings.json](badminton_rankings.json) | The latest world ranking lists, with their date |
| [badminton_recent.json](badminton_recent.json) | The latest finals in all five events |
| [calendar.json](calendar.json) | The full calendar |
| [sports_health.json](sports_health.json) | When each source was last tried and last worked |

**Keep these names, places and shapes.** The device reads the first four and the server reads all six. [manual_events.json](manual_events.json) is the hand-checked event list. It is the only data file to edit by hand.

## What runs by itself

Times are UTC. GitHub often starts these late and skips some, which is expected.

| Job | When | What it does |
| --- | --- | --- |
| [Fred Sports Backend](.github/workflows/fred_backend.yml) | :17 and :47 every hour | Badminton results and rankings, when due |
| [Update Fred Chess](.github/workflows/update_chess.yml) | :13 and :43 every hour | Chess standings, when due |
| [Update Fred Calendar](.github/workflows/update.yml) | 06:23 daily | Calendar tidy-up |
| [Is Fred's feed healthy?](.github/workflows/watch.yml) | 07:41 daily | Turns red if a source has been stuck for two days |
| [Check the code](.github/workflows/checks.yml) | Code changes, and Mondays | Offline tests |

The other three workflows only run by hand. Each source is separate. If one fails, the others carry on, the last good results stay with their date, and it is tried again after one hour, then every three.

## Is it healthy?

Open the [Actions page](https://github.com/BIue-Rabbit/fred-data/actions). If the newest "Is Fred's feed healthy?" run is green, all is well. If it is red, open it and read the message.

| Message | What to do |
| --- | --- |
| No good update since a date | Wait a day. It usually mends itself. If not, the site has probably changed its pages or its rules, so the code needs a look |
| The automatic jobs have stopped running | Open each scheduled job on the Actions page and choose **Enable workflow**. GitHub switches them off after 60 days without any change here |
| The badminton site disagrees with a date | Check the event on the official BWF site, then correct manual_events.json |
| The published files are not valid | Undo the last change with `git revert`. Never move the branch back, because the server only accepts newer commits |

For a trial run that saves nothing, open **Fred Sports Backend** and choose **Run workflow**.

## Settings it needs

These are repository variables, under **Settings > Secrets and variables > Actions > Variables**.

| Variable | Value | Meaning |
| --- | --- | --- |
| `FRED_SPORTS_PIPELINE` | `split-v1` | Says which version of the jobs may run |
| `FRED_ENABLE_AUTO_PUBLISH` | `true` | The main switch. Any other value stops all automatic saving |
| `FRED_FIDE_CALENDAR_APPROVED` | leave unset | `true` would also read FIDE's calendar page |
| `FRED_BWF_CALENDAR_APPROVED` | leave unset | `true` would also read BWF's calendar page |

The secret `BADMINTON_API_KEY` is only used by one trial run by hand. The live feed does not need it.

## Where the data comes from

- **Badminton results and rankings:** [Badmintok](https://badmintok.my/about), under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Rows are selected, names simplified and scores rearranged. Fred follows the site's robots.txt and stops if it says so.
- **Chess standings:** [Lichess broadcasts](https://lichess.org/broadcast), through its [public API](https://lichess.org/api#tag/Broadcasts).
- **Dates:** the [BWF World Tour](https://bwfworldtour.bwfbadminton.com/), [FIDE](https://www.fide.com/) and organisers' own pages. Each event links to its source.
- **Headlines and earlier results:** each one links to its publisher.
- **Research only:** public games and puzzles from the [Lichess database](https://database.lichess.org/) (CC0), and the badminton datasets named in [docs/FRS.md](docs/FRS.md).

This is an independent personal project with no link to BWF, FIDE, Lichess or Badmintok. The data keeps its owners' terms. No licence is given for the code.

## What is where

| Folder | Contents |
| --- | --- |
| [scripts/fred_public](scripts/fred_public) | The collector: reads the sources, checks everything, writes the six files |
| [scripts](scripts) | The daily health check and calendar and news helpers |
| [tests](tests) | Offline tests, including six invented weeks of faults |
| [research](research) | Finished chess and badminton experiments. Nothing live uses them |
| [docs](docs) | [How the feed works](docs/FRED_BACKEND.md), and notes on the rating research |

To run the tests:

    python3 -m unittest discover -s tests/feed
    PYTHONPATH=research/badminton python3 -m unittest discover -s tests/badminton

Never add personal games, private analysis, restricted datasets, passwords or keys, even in logs.
