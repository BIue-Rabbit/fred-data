# Fred sports backend

## Run a read-only preview

1. Open [Fred Sports Backend](https://github.com/BIue-Rabbit/fred-data/actions/workflows/fred_backend.yml), choose **Run workflow**, select the current **main** branch and run once.
2. Check that the **preview** job succeeded and the **feed** job was skipped. The preview has read-only repository access. It validates temporary files and reports counts in the run summary. It has no publish checkbox and needs no provider key.
3. Review the source checks, warnings, ranking issue, latest final dates, parsed disciplines, chess lookups and calendar counts. A successful run can retain earlier data. Zero chess lookups leave live table retrieval untested. A broadcast covering only some boards cannot establish full standings.

The [first preview](https://github.com/BIue-Rabbit/fred-data/actions/runs/50546477033) parsed five ranking lists and five final disciplines. It excluded board subsets and made zero player-table lookups. Its output remained temporary.

## Which jobs write data

| Mode | Writers | Timing in UTC |
| --- | --- | --- |
| Default | [Update Fred Chess](.github/workflows/update_chess.yml) writes chess.json and [Update Fred Calendar](.github/workflows/update.yml) writes calendar.json | Chess at minutes 13 and 43, calendar daily at 06:23 |
| Managed, separately approved | [Fred Sports Backend](.github/workflows/fred_backend.yml) replaces both writers and commits changed public data together | Scheduled at minutes 17 and 47, with per-source refresh intervals |

Leave repository variables `FRED_SPORTS_PIPELINE` and `FRED_ENABLE_AUTO_PUBLISH` unset for preview. The managed schedule requires both `FRED_SPORTS_PIPELINE=managed-v1` and `FRED_ENABLE_AUTO_PUBLISH=true`. No manual dispatch can publish through the current backend. Old workflow revisions have different permissions and controls.

Before enabling managed mode, confirm branch permissions, review an eligible complete chess table and verify forward calendar coverage. The managed collector preserves saved dates but stops the legacy FIDE and BWF calendar fetches. Its badminton source mainly covers completed events. Avoid switching writers while a previous job is still running.

To return to the independent schedules, set `FRED_ENABLE_AUTO_PUBLISH=false` first, allow in-flight jobs to finish and unset `FRED_SPORTS_PIPELINE`. This does not undo earlier data commits. If required, restore only affected snapshots from a verified good revision through a reviewed change.

[GitHub schedules](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule) can run late or be dropped. Public schedules can be disabled after 60 days without repository activity. Check the latest actual run if data stops advancing.

## Data contract

The [producer](scripts/fred_public/run.py) validates six outputs before the scheduled writer can commit them. Only the first four are consumed by the device.

| File | Managed contents |
| --- | --- |
| `fred.json` | Schema 1, up to three chess and four badminton event windows, three chess tables of five players, eight linked badminton items and an explicit hold on FRS predictions |
| `chess.json` | Standings by event and source ID. A stale table can be retained separately so it does not block a fresh device update |
| `badminton_rankings.json` | One complete issue with ten men's singles entries and five each for women's singles, men's doubles, women's doubles and mixed doubles |
| `badminton_recent.json` | Latest complete scored finals per discipline. Older categories survive a partial update |
| `calendar.json` | Full calendar, including curated event IDs and explicit status changes |
| `sports_health.json` | Generated on managed publication. Source attempts, successful checks, held observations and coverage flags |

An empty or failed response does not establish that no matches happened. A ranking issue date, match date, article publication date and source check can all differ. Generated bulletins label their displayed date as the ranking issue or final date. Source publication time remains unknown where unavailable. Home shows tournament starts. Individual upcoming badminton pairings are outside this feed.

## Sources and boundaries

[Public Lichess broadcasts](https://lichess.org/api#tag/Broadcasts) supply selected tournaments and published player ranks. Curated dates and reported results retain their source links. Team events and split-board groups do not provide a complete individual table.

[Badmintok](https://badmintok.my/about) independently compiles reported BWF [rankings](https://badmintok.my/rankings), tournament data and results under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The managed feed selects rows, normalises display labels, rearranges score columns and creates short factual summaries. Retain the source links, attribution and change notice when reusing these tables. This is a secondary source. No first-party BWF certification is implied.

The older combined builder, keyed diagnostics and FRS research scripts are separate from this workflow. The current producer does not republish keyed API results or download historical model data. Historical source and model investigations are documented in [FRS research](FRS_RESEARCH.md) and the [incremental checkpoint](FRS_INCREMENTAL.md).

The two independent writers and the managed writer use the standard GitHub Actions bot author for new commits. The earlier label `fred-bot` came from the Git author configuration in the independent workflows. Existing commit history is preserved.
