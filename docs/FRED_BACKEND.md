# Fred sports backend

## Run a read-only preview

1. Open [Fred Sports Backend](https://github.com/BIue-Rabbit/fred-data/actions/workflows/fred_backend.yml), choose **Run workflow**, select the current **main** branch and run once.
2. Check that the **preview** job succeeded and the **badminton-snapshot** job was skipped. The preview has read-only repository access. It validates temporary files and reports counts in the run summary. It has no publish checkbox and needs no provider key.
3. Review the source checks, warnings, ranking issue, latest final dates, parsed disciplines, chess lookups and calendar counts. A successful run can retain earlier data. Zero chess lookups leave live table retrieval untested. A broadcast covering only some boards cannot establish full standings.

The [first preview](https://github.com/BIue-Rabbit/fred-data/actions/runs/50546477033) parsed five ranking lists and five final disciplines. It excluded board subsets and made zero player-table lookups. Its output remained temporary.

## Which jobs write data

| Scheduled writer | Role | UTC |
| --- | --- | --- |
| [Update Fred Chess](../.github/workflows/update_chess.yml) | Chess broadcasts and standings | Minutes 13 and 43 |
| [Update Fred Calendar](../.github/workflows/update.yml) | Calendar selection and discovery | Daily at 06:23 |
| [Fred Sports Backend](../.github/workflows/fred_backend.yml) | Badminton season, finals and rankings when due | Minutes 17 and 47 |

All three share one concurrency group and validate the same six files. Each scheduled job requires this repository, main, `FRED_SPORTS_PIPELINE=split-v1` and `FRED_ENABLE_AUTO_PUBLISH=true`. Leave both variables unset during review. A manual dispatch cannot publish. Never rerun a historical writer. Keep optional FIDE and BWF calendar access off unless separately approved.

Before activation, verify the migration receipt, source freshness, branch permissions, eligible complete chess standings and coverage ahead. Badmintok mainly covers completed events. Each writer checks the parent, makes one commit if needed and stops on a refused push. Recompute from the latest verified main.

To pause after migration, disable all three workflows, drain queued and active runs and clear the publication gate. Preserve the highest verified calendar revision, explicit stops, return markers and table observations. Repair forward with a complete checked snapshot. Never restore individual files, rewind the branch, rerun migration or use a legacy writer.

[GitHub schedules](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule) can run late or be dropped. Public schedules can be disabled after 60 days without repository activity. Check the latest actual run if data stops advancing.

## When a source fails

Chess, badminton results and rankings are checked and marked separately. A failure never removes data. The last good rows stay with their own date.

| Situation | What happens |
| --- | --- |
| Dropped connection or server fault | One more try in the same run after 15 seconds, then again after an hour, then every three hours |
| robots.txt bans this collector, or gives no answer | No page is requested. Tried again as above |
| No robots.txt (404) | Allowed, as RFC 9309 says. A crawl delay is respected up to three minutes per run |
| Finals not posted yet | Not a fault for three days. Checked every four hours |
| A retirement or walkover in a final | Not published, because there is no full score. Not a fault |
| No new ranking list | Not a fault until the list is more than 16 days old |
| No season page yet in a new year | Last year's page is read until a main event of the new year has finished |
| Small date difference between Badmintok and manual_events.json | The manual entry stands. More than seven days apart raises `calendar-conflict`, which clears when they agree |
| A source moves its own event by up to 14 days | The new dates are used, marked `rescheduled` |
| Unusable entry for an amateur or future chess event | Ignored |

The rules live in [robots.py](../scripts/fred_public/robots.py), [transport.py](../scripts/fred_public/transport.py) and [run.py](../scripts/fred_public/run.py). The [offline tests](../tests/feed) play six invented weeks of faults through them. [Is Fred's feed healthy?](../.github/workflows/watch.yml) turns red when a source has been stuck for two days.

From 4 January 2027 international badminton uses three games to 15. A 15-point final carries `"scoring": 15`. Both systems are accepted.

## Data contract

The [producer](../scripts/fred_public/run.py) validates six outputs before the scheduled writer can commit them. Only the first four are consumed by the device.

| File | Managed contents |
| --- | --- |
| `fred.json` | Schema 1, up to three chess and four badminton event windows, up to three chess tables of up to six players each, eight linked badminton items and an explicit hold on FRS predictions |
| `chess.json` | Standings by event and source ID. A stale table can be retained separately so it does not block a fresh device update |
| `badminton_rankings.json` | One complete issue with ten men's singles entries and five each for women's singles, men's doubles, women's doubles and mixed doubles |
| `badminton_recent.json` | Latest complete scored finals per discipline. Older categories survive a partial update |
| `calendar.json` | Full calendar, including curated event IDs and explicit status changes |
| `sports_health.json` | Generated on managed publication. Source attempts, successful checks, held observations and coverage flags |

The same positive integer `calendar_revision` appears in calendar.json and fred.json. A changed full or ordered compact calendar advances once. Unchanged retries retain the revision. A stopped edition can return only by reviewed decision with the matching stable ID. Keep its `reinstated_revision` until the next stop. Table withdrawals require separate dated authority.

An empty or failed response does not establish that no matches happened. A ranking issue date, match date, article publication date and source check can all differ. Generated bulletins label their displayed date as the ranking issue or final date. Source publication time remains unknown where unavailable. Home shows tournament starts. Individual upcoming badminton pairings are outside this feed.

## Sources and boundaries

[Public Lichess broadcasts](https://lichess.org/api#tag/Broadcasts) supply selected tournaments and published player ranks. Curated dates and reported results retain their source links. Team events and split-board groups do not provide a complete individual table.

[Badmintok](https://badmintok.my/about) independently compiles reported BWF [rankings](https://badmintok.my/rankings), tournament data and results under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The managed feed selects rows, normalises display labels, rearranges score columns and creates short factual summaries. Retain the source links, attribution and change notice when reusing these tables. This is a secondary source. No first-party BWF certification is implied.

The keyed diagnostics and FRS research scripts are separate from this workflow. The current producer does not republish keyed API results or download historical model data. Historical source and model investigations are documented in [FRS research](FRS_RESEARCH.md) and the [incremental checkpoint](FRS_INCREMENTAL.md).

All three scheduled writers use the standard GitHub Actions bot author for new commits.
