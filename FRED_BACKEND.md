# Fred sports backend

## How to run
Upload the four files in scripts/ to the existing scripts/ directory, and
fred_backend.yml into .github/workflows/. Run **Fred Sports Backend** with
the publish switch off first. This creates a feed preview and runs historical
FRS parity and data-rights checks simultaneously, with no repository data
changes. It does not replace existing calendar or chess workflows.

Once the preview is accepted, run again with **publish** checked to generate
root fred.json. To enable automatic updates create the Actions repository
variable FRED_ENABLE_AUTO_PUBLISH with value true. The schedule is every two
hours; successful whole-day API result requests are cached, news source
attempts are spaced six hours apart, no data is fetched on skipped scheduled
jobs. Manual previews can intentionally refresh news. Existing chess/calendar
files remain the authoritative sources; Fred's future firmware can still read
chess.json independently for faster live chess standings.

## Rights
The free badminton API key is used only via existing BADMINTON_API_KEY secret.
Until permission to republish API results in this repository is confirmed,
the combined feed omits API player-level results. Manual preview reports
normalized match counts, not result rows, in the artifact. Once the service
terms allow this use, the repository owner can set Actions variable
FRED_ALLOW_API_REPUBLICATION=true. This does not bypass any API limits.
No odds, paid endpoints or API credentials are stored.

The data-rights job inspects the specific Dataverse candidate DOI, file names,
access restrictions, version and licence; it does not download the data.
Current historical FRS training data is not automatically republished.
Wikidata was rate limited; age evaluation was skipped, not passed.
The 2015–2016 ranking archive does not overlap the 2019–2023 diagnostic
period and lacks an identified licence. ShuttleSet inventory succeeded, but
has limited participants and no verified chronological linkage yet.

## Feed format
Root fred.json schema 1 has a maximum serialized size of 64 kB, at most
4 active/upcoming priority 1–2 events per sport, four compact chess
tournaments (up to six standing rows each), 12 recent source-linked
badminton headlines, and an API badminton section (men's singles first,
all five disciplines, at most 24 results). An empty valid result day is
distinguished from an unavailable request. Cached news is preserved on
source errors for up to 30 days. URL-derived BWF dates are display only.
News is not treated as verified injury or retirement information.

FRS runtime has a strict pre-date training cutoff, ensemble probability
method, experience group and historical parity verification. Tournament
calculation uses those match probabilities and the explicit draw format from
tournament_frs.py. Neither real rankings nor live predictions are public yet:
we need verified reuse rights, complete results since the historical snapshot,
identity alignment, and actual verified draws. The feed contains explicit
empty/status placeholders rather than invented players or probabilities.

Automated commits use the standard github-actions[bot] identity, not
fred-bot. Old commits and older workflows are untouched.
