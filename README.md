# Fred sports data

Public professional chess and badminton data for FredOS. The device reads the four JSON files below and keeps local copies for offline use.

| File | Purpose |
| --- | --- |
| [fred.json](fred.json) | Home and Upcoming events, badminton news and a compact chess fallback |
| [chess.json](chess.json) | Selected professional standings |
| [badminton_rankings.json](badminton_rankings.json) | Dated reports of BWF rankings across all five disciplines |
| [badminton_recent.json](badminton_recent.json) | Latest verified finals by discipline |

The [full calendar](calendar.json) and [curated event list](manual_events.json) are inputs to the feed. A successful calendar or chess run alone does not refresh the other files. Check each observation date before treating data as current.

## Operations

Start with the [sports backend guide](docs/FRED_BACKEND.md) and [workflow history](https://github.com/BIue-Rabbit/fred-data/actions). Manual runs of **Fred Sports Backend** on the current main branch are read-only previews. A preview never updates the files above.

The public producer lives in [scripts/fred_public](scripts/fred_public). Chess, calendar and badminton run independently when authorised. All three use the same six-file snapshot. With publication off, no scheduled feed job writes. Check [source health](sports_health.json) for the latest evidence. Other manual workflows include research, diagnostics and historical experiments. They are outside the public feed refresh.

## Repository map

| Location | Contents |
| --- | --- |
| [scripts](scripts) | Public sports producer, independent collectors and their news and chess helpers |
| [docs](docs) | Backend guide, source boundaries and FRS research notes |
| [research/chess](research/chess) | Chess benchmarks and analysis experiments |
| [research/badminton](research/badminton) | FRS research and evaluation code |
| [tests/badminton](tests/badminton) | Offline model tests. Run from the repository root with `PYTHONPATH=research/badminton python3 -m unittest discover -s tests/badminton` |
| [tests/sources](tests/sources) | Explicit network diagnostics. Keep these separate from offline test discovery |
| [archive](archive) | Historical release checklist and retired backend helpers |

The [workflow definitions](.github/workflows) remain in GitHub's required directory. The old combined builder and standalone metadata check in [archive/scripts](archive/scripts) are kept for reference. They have no active workflow callers. For a historical replay use the [pre-move revision](https://github.com/BIue-Rabbit/fred-data/tree/5567e5a49b6aa11bab7c4d3a552453b88ed70923) with its original paths. The archived checklist records a past project state.

## Research and privacy

[FRS](docs/FRS.md), [incremental processing](docs/FRS_INCREMENTAL.md) and [research notes](docs/FRS_RESEARCH.md) describe independent models. Reported BWF rankings and FRS estimates are separate. The public producer has no live prediction input.

Keep personal game histories, private analysis, restricted datasets and credentials out of this public repository, including workflow logs and artefacts.
