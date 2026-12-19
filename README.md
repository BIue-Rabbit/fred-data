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

Start with the [sports backend guide](FRED_BACKEND.md) and [workflow history](https://github.com/BIue-Rabbit/fred-data/actions). Manual runs of **Fred Sports Backend** on the current main branch are read-only previews. A preview never updates the files above.

The public producer lives in [scripts/fred_public](scripts/fred_public). The separate calendar and chess collectors remain available while managed publication is off. Other manual workflows include research, diagnostics and historical experiments. They are outside the public feed refresh.

## Research and privacy

[FRS](FRS.md), [incremental processing](FRS_INCREMENTAL.md) and [research notes](FRS_RESEARCH.md) describe independent models. Reported BWF rankings and FRS estimates are separate. The public producer has no live prediction input.

Keep personal game histories, private analysis, restricted datasets and credentials out of this public repository, including workflow logs and artefacts.
