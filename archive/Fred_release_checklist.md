# Fred — master release checklist

This is the single source of truth for the remaining development work before Fred is given to Caeden. Check items only after the implementation and the stated acceptance test pass. Do not equate a successful Python job, static source check or demo with tested hardware functionality.

## Starting point and test status (18 December 2026)

- [x] Working Core2 v0.7.1 uploaded; Esmée reports the basic functionality works.
- [x] Chess.com personal ratings, birthday screen, Wi-Fi setup, basic menus and cache paths exist.
- [x] FRS ensemble runtime reproduces historical diagnostic scores for all five disciplines.
- [x] Source-linked badminton news preview returned 11 headlines.
- [x] Knockout simulator passed exact/Monte Carlo checks on fictional draws.
- [x] Harvard Dataverse singles dataset identified; metadata reports CC BY 4.0, version 3.0, files unrestricted.
- [ ] v0.7.2 usability improvements (prepared, not uploaded): fold into v0.8, not a separate release.
- [ ] v0.8 first implementation batch prepared: dashboard, grouped navigation, persistent display settings, no forced return-home timeout, static red panda, private USB coach-pack import and first-move training board; synthetic Stockfish workflow and sports usability scripts included. Local Python syntax and sports self-tests pass. Pending GitHub engine run and Core2 compile/upload/touch test. This is not completion of the full chess coach or final design.
- [ ] Final device release: every relevant item below must be tested or explicitly deferred with reason. No Snake.

## A. Interface and identity

- [ ] Original retro handheld design: restrained pixel typography/icons, distinctive Fred colour palette, strong visual hierarchy, consistent spacing and touch targets.
- [ ] Default glanceable Home screen based on approved concept: clock/date, battery, personal Rapid rating/change, next important sports event, simple Menu/Sports shortcuts. Do not crowd the screen. No permanently displayed red panda; leave room for occasional transient animation. Keep alternate Home layouts selectable.
- [ ] New main sections: Chess, Badminton, Fred, Settings. News and FRS inside Badminton; learning inside Chess.
- [ ] Consistent Back, Previous, Next, home and contextual actions; back returns to actual parent screen; no invisible tap regions.
- [ ] Remove unsolicited return-home timeout on reading/training pages; support deliberate low-power idle behaviour.
- [ ] Design at actual 320x240 resolution: check text wrapping, long tournament/player names, contrast, glyph coverage, legibility, no clipping or truncated critical information.
- [ ] Hide unavailable experimental screens rather than displaying empty placeholders; honest empty, loading, stale and error states.
- [ ] Reduce full-screen flicker; update only changed regions where practical; test all pages and edge touch positions on Core2.

## B. Chess — performance and professional coverage

- [ ] Personal Rapid, Blitz and Bullet ratings, separate correct update times, rating changes, personal bests, public game/result totals.
- [ ] 7-day/30-day rating history and mini graph from dated snapshots or permitted public game archives; do not invent missing history.
- [ ] Recent wins/draws/losses, milestones, optional restrained comments. History survives reboot.
- [ ] Professional selection: prioritize world championship cycle, Rapid/Blitz Worlds, Olympiad and selected elite invitationals (Tata Steel Masters, Norway Chess, Grand Chess Tour, Sinquefield); no minor event filler.
- [ ] Current round and tournament status; standings with games played/score and source date. Format-aware views for round-robin, knockout and rapid/blitz; don't fabricate standings where unavailable.
- [ ] Recently completed major results, upcoming dates and countdowns; distinguish date-only from known start times; avoid duplicates and clearly identify source.
- [ ] Verify public Chess.com/Lichess data retrieval and source limitations; no account passwords or private game history required.

## C. Chess — learning and offline training

- [x] Initial GitHub synthetic-game integration test: Stockfish 17, python-chess 1.11.2, one completed game and one training position generated successfully (user-supplied run log). This does not establish accuracy or verify the device.
- [x] Engine experiment 01: independent cold searches at 12k, 48k and 150k nodes vs 600k-node reference; evaluation stability, centipawn and expected-outcome loss labels, candidate regret, both-colour mate checks. Synthetic corpus first; then test on representative licensed human games. GitHub completed 32 positions; CP loss MAE 27.17/19.87/17.67 at 12k/48k/150k nodes, respectively; 150k found all 10 CP-labelled mistakes; two reference inversions; no policy adopted.
- [x] Engine experiment 02: human rated game sample, Lichess CC0 January/February 2013 selection/test archive, staged 12k/48k/150k strategies versus 600k/1.2m reference, report unstable labels, stratify by rating/phase and select policy only on selection portion. Completed 72 positions, five stable WDL positives on held-out split and zero on selection; no policy selected. Provisional 48k ordinary analysis only, deep verification needed.
- [x] Engine experiment 03: CC0 Lichess puzzle starts, legal setup/solution replay, mate-in-one enumeration, MultiPV 48k to 1.2m budget, compare CP/WDL/combined near-best acceptance and ambiguity; 36/36 published starts agree at all budgets; no deeper acceptance changes. Curated examples and top-four limit do not establish uniqueness for own-game puzzles.
- [x] Chess motif experiment 01: original geometric rules over solution moves for forks, absolute pins, skewers, discovered attacks, double check, undefended captures, back rank mate, promotion and underpromotion; compare enriched CC0 puzzle tags, retain evidence and avoid causal attribution; 460 puzzles completed, fixture tests passed. Tag agreement precision/recall: fork .581/1, pin .737/.509, skewer .50/1, discovered attack .417/.690, double check 1/1, hanging piece .210/1, back rank mate .581/1, promotion and underpromotion 1/1; sampled tags incomplete and enriched, not causal accuracy. Geometry alone must not drive player weakness attribution.

- [x] Chess learning research: per-theme Bayesian grid posterior conditioned on difficulty and unaided first solves, separate review schedule, uncertainty, synthetic frozen-holdout comparisons against raw accuracy and fixed prior, drift/noise stress case; provisional selection policy and no real learning-gain evidence. GitHub self-test and synthetic experiment passed: matched log loss .3120 vs fixed .4986 and raw .6241; drift/noise .4546 vs fixed .6135 and raw .6478; 90% interval coverage .8963 matched and .7037 drift/noise. Adaptive target-distance .1594 vs random .4097. No human learning gains established.

- [x] Dynamic learning research: 15 candidate configurations, separate selection/test seeds, 36 test learners per scenario, 3240 held-out attempts per scenario, online forecast before updating. Selected q=30 rating points per square-root day, symmetric response noise .03. Dynamic vs tuned static average log-loss improvement .00834 (95% interval .00609–.01075); dynamic coverage .990/.818/.807/.845 for stable/gradual/abrupt/noisy scenarios. Original online .936/.566/.397/.524. Dynamic model worse on stable data; synthetic only; provisional implementation choice, not validated human skill or learning gains.

- [x] Opening research 01: exact-position grouping at 4/8 white and 5/9 black plies (same-depth transpositions, castling and en-passant rights), format/colour cohorts, Elo expected-score baseline, hierarchical regularised opening offset versus other reached positions, working uncertainty intervals, sample guards (8 group/12 other), observed continuations and eventual PGN ECO/name tags. Local and GitHub fixtures passed; January/February 2013 CC0 chronological benchmark 104776 training and 104650 test player-game observations. Early position log loss Elo .610831, personal .616938, opening .618475 (49720 eligible; only 11528 opening covered); deeper Elo .610674, personal .616938, opening .617192 (49498 eligible; only 1713 covered). No predictive adjustment adopted; descriptive repertoire analysis retained. Correlated observations, no significance test, not causal; engine evidence required for error diagnosis.

- [ ] Personal mistake-to-puzzle research 01: exact immediate mate enumeration including alternative solutions; provisional 48k screening, all legal roots independently at 150k and 600k and accepted/played/close roots rechecked at 1.2m; meaningful CP and WDL loss, ambiguity and stability rejection; legal illustrative PV and history guard. Bounded one-move exercise pack, no claim of uniqueness from search, no motif attribution, private completed-game input supported. Statistical and chess fixtures passed; historical aggregate benchmark returned zero accepted puzzles from 36 positions, three candidates rejected (audit unstable, unclear alternative, not significant). Generator not production-ready.

- [x] Mistake yield research: 360 stratified historical positions, 30 ordinary candidates and one exact missed-mate exercise; 12 ordinary candidates deeply investigated, 18 deferred. Zero strict engine-graded puzzles, seven confirmed ungraded reviews, five rejected by both. GitHub benchmark passed. Retain curated tactics and exact exercises for grading, guided reviews for personal mistakes; not a population yield estimate or end-to-end feature test.

- [ ] Spaced revision research: offline-friendly dated card state, bounded daily queue, first unaided outcome only, hinted/failed attempt scheduled next day, JSON round-trip, fixed 3/7-day, expanding and adaptive 80/90% target heuristics. Local tests and full synthetic benchmark passed: 40 learners per world, 60 initially introduced cards, 90 days, 8/16 daily review caps, seven-day delayed probe. Eight-review cap saturated all policies; at 16, fixed seven-day schedule generally competitive, fixed three-day higher retention but higher workload. No human validation or device integration; GitHub reproduction pending. Avoid bulk introduction; actual practice data needed before tuning.

- [x] Endgame research: GitHub chess fixtures and historical benchmark passed (108 positions, 18 per category). Against 600k-node reference, 48k and 150k both detected 10/10 large losses, with 1 and 0 false positives respectively; classification agreement 97.2% and 98.1%, one inversion excluded. Two conversion and five defensive loss labels; exact immediate mate and terminal draw events also recorded. Retain provisional 48k screening and deeper verification. Stratified reused historical archive, finite engine reference, no tablebase proof or device validation.

- [x] UX decision (Esmée, 18 Dec): Fred must not feel like homework. All training is voluntary, no daily quotas, due counts, overdue notifications, streak pressure, penalties for inactivity or unsolicited assessments. Revision and skill estimation operate quietly only when the user chooses to practise. Optional hints, skip, exit and lighthearted feedback; full sports/keychain experience remains independent of training. This is a design decision, not a tested implementation.

- [ ] Playable, original pixel chessboard with clear squares, colours and touch-to-select then tap-destination controls; use appropriate orientation for side to move.
- [ ] Build a compact rated offline puzzle pack using Lichess CC0 puzzle data (https://database.lichess.org/#puzzles); retain ID, theme, rating, position and solution, attribute source. No huge database on device.
- [ ] Validate FEN and moves using a chess rules library on backend; first listed Lichess move is opponent's preceding move, so show the position after it. Use correct side to move, promotions, special moves and alternate mate-in-one solutions.
- [ ] Optional featured puzzle plus offline practice by tactical theme (forks, pins, skewers, discovered attacks, mates, endgame); difficulty bands and short/long puzzles suitable for an experienced player.
- [ ] Puzzle feedback: correct/incorrect, retry, optional hint, full solution, short original explanation of tactical idea. Don't call an unverified alternative illegal; clearly distinguish legal from expected solution.
- [ ] Local training progress: completed/attempted, accuracy, private optional progress, missed puzzle review/spaced repetition, adaptive difficulty based on his local solves, no fake Chess.com/Lichess rating changes.
- [ ] Opening study: compact original/open-data opening lines with named variations, board replay and recall mode; avoid a giant opening encyclopedia.
- [ ] Endgame and tactical mini-lessons with example positions, optional historical master-game position/replay where permissions verified.
- [ ] **Core release feature, not optional:** personalised coaching from Caeden's completed public Chess.com games (caedenph), subject to permitted access. Incrementally ingest, deduplicate and cache game IDs, PGNs, results, clock data where available and dates; exclude ongoing games. No passwords, no publication of private training profiles.
- [ ] GitHub Stockfish batch engine: pinned version/settings, fixed resource budget, legal PGN replay, side-normalised evaluations and mate handling, reproducible analysis and cached results; test known tactical positions and both colours. Prioritise recent, consequential games; never analyse every position repeatedly.
- [ ] Postgame review: best move, biggest errors, missed mates, lost winning positions, key turning points, evaluation graph, average centipawn loss (document conventions and mate exclusions), phase-specific performance and board replay. Avoid unsupported labels or invented explanations; link findings to actual positions.
- [ ] Personal mistake-to-puzzle generator: select meaningful, sufficiently stable positions in completed games, validate best lines and tolerable alternatives, convert them to offline FEN/solution packs and allow replay of the actual move. Test engine-confirmed answers and legal alternatives.
- [ ] Personal opening repertoire map: opening/variation and colour breakdown, frequency, performance vs opponent strength, common deviations, positions leading to trouble, sample size and uncertainty. Compare opening performance to baseline, not just raw win rate; recommend targeted recall drills.
- [ ] Skill and weakness profile: detect supported tactical patterns, conversion of advantages, defensive errors, phase performance, clock-management issues where clock data is present and recurring mistakes. Distinguish reliable signals from small samples; do not claim personality or mental-health assessments.
- [ ] Adaptive learning scheduler: choose own-game positions and licensed external puzzles based on demonstrated mastery, errors, difficulty, recency and spaced repetition. Track per-theme progress and revisit unresolved mistakes; use a baseline and test selection logic offline.
- [ ] Personal weekly chess report: concise highlights, notable games, recurring weaknesses, recent improvement and actionable training recommendations. Make available on Fred offline, while keeping optional detailed analysis separate for readability.
- [ ] Personal chess statistical research (original approved proposals): opponent-adjusted performance rating, rating regression/trend, confidence intervals, exponentially weighted form, rating volatility, Bayesian opening estimates, change-point detection, streak autocorrelation, and Monte Carlo rating trajectories with uncertainty. Compare against simple baselines on chronological held-out games; do not promise improvement or reliable forecasts when samples are sparse.
- [ ] Additional descriptive analytics: colour and opening splits, time-of-day/format, game termination and playing habits, milestones/records, streaks and performance following losses (clearly descriptive, not a diagnosis of tilt). Account for opponent strength and confounding factors; no false precision.
- [ ] Chess analysis documentation: explain mathematical choices, Stockfish settings, measures, validation, data sources and limitations; include worked examples. Test backend resource consumption and bounded feed size; do not expose credentials or publicise personalised analytics unnecessarily.
- [ ] Training works entirely offline using cached pack; update when connected, preserve progress, mark solved puzzles to avoid repeats, verify no excessive RAM/storage use and no network needed for every move.
- [ ] Test on 320x240 screen with both sides, a full multi-move puzzle, invalid moves, back/retry, hints, promotion, mate-in-one alternatives, restart and cache exhaustion. Use a FEN/move test set.
- [x] Scope decision (Esmée): exclude playing full games against Fred, saving/resuming unfinished games and local two-player chess. No Snake. Focus on interactive training, personal coaching, game review and professional game viewing; no multiplayer or on-device opponent work planned. Keep Stockfish on the backend for completed-game analysis. Puzzle and learning progress still persists.
- [ ] Professional game study: featured games, live board positions and engine evaluation where permitted and available, cached master-game review; prioritise elite events and avoid redundant live requests.

- [x] UX priority decision (Esmée, 18 Dec): personal chess analyst first, optional puzzles as entertainment alongside sophisticated personal statistics. Performance, playing-style evidence, reasons for game outcomes, individual game review, openings and professional chess take precedence over coaching; no forced lessons, goals, reminders or homework. Understated commentary must be specific to verified observations, not repetitive or artificially sarcastic. Decision only, not device implementation.
- [x] Personal performance research 01: chess_performance.py accepts saved completed rated standard Chess.com JSON archives locally; reads PGN rating/result headers, deduplicates games, rejects conflicting IDs/administrative results, separates rapid/blitz/bullet, reports opponent-adjusted fractional score, penalised Elo offset, approximate seven-day block intervals, exponentially weighted form, colour/opposition/time-control/time-of-day splits, recorded rating summaries, session proxies, post-result patterns, termination and streak records. Local syntax and synthetic safeguards passed. GitHub historical benchmark passed (326 profiles, 9868 matched player-game observations): fractional log loss Elo .612146, static .621193, 7/14-day .623578, 30-day .626863. Retain descriptive analytics, no forecast adjustment adopted. Correlated observations, exploratory historical archive and one-day embargo. No personal data in workflow artifacts; not yet integrated with engine analysis, private transfer or Core2. No causal inference or forecasts adopted before validation.

- [x] Game review integration prototype: chess_game_review.py combines private completed-game archive ingestion and performance report with both-colour 48k Stockfish screening, capped 150k/600k verification of candidate errors, immediate-mate review, phase splits, descriptive move frequencies and bounded game highlights/evaluation trace. Local core/syntax checks and GitHub Stockfish 17 synthetic completed-game integration passed for both colours (user-supplied log). Real private archives and device validation still pending. No causal personality labels, public personal report or live-game analysis; ungraded engine alternatives only.

- [ ] v0.9 analyst display integration: chess_analyst_pack.py converts the local private report into an ASCII USB ANALYST payload capped at 6800 bytes, with mode-separated performance/uncertainty, colour/opponent splits, session proxies, records, phase and move profiles, sampled engine expectation graphs and up to five recent game reviews with verified key positions when available. Budget prioritises format overview and reviewed games; omitted content stays in full Mac report. Local self-tests and actual report-contract synthetic stress test (all three formats, 23 cards, five games, 6513 bytes) pass. Fred_v0.9.ino adds My Chess > Performance / Game Reviews / optional Puzzles, separate cached analyst import, fictional demo labelling and demo-over-real protection, removes permanent panda. Firmware static delimiter check only; GitHub full fixture converter and Core2 compile/import/reboot/touch/display tests pending. The local personal report workflow and adaptive/automatic updates, rating trend visual and repertoire map are not yet integrated.

## D. Badminton — useful both in and out of season

- [ ] Default men's singles; selector for WS, MD, WD, XD; readable doubles partner names and correct score orientation.
- [ ] Reliable completed results across days, active matches/fixtures where free and permitted, recent major tournament results retained even between tournaments.
- [ ] Calendar prioritizes Super 1000, Super 750, world championships, World Tour Finals, Olympics and selected Super 500 events. Active event, next match/event, countdown, actual availability and no-match status distinct from data failure.
- [ ] Tournament detail: actual draw, rounds, progress, entrants, results; verify event identity and actual draw position, handle byes and withdrawals, never invent fixtures.
- [ ] Official rankings where free, usable and attributable; distinguish official BWF points from FRS strength; stale badges.
- [ ] Filter news to relevant changes: injuries, withdrawals, returns, partnerships, ranking shifts, upset results and draws. Add verified short factual context/why it matters, source/date and link/reference; avoid filler and headline-only clutter.
- [ ] Treat player status as reviewable evidence, not medical diagnosis or automatic rating change. Respect blocked sources and distinguish URL-derived dates from publisher timestamps.

## E. FRS research and operational predictions

- [ ] Preserve frozen ensemble and reproduce known history; tests protect canonical identities, same-day batching, future leakage, duplicates and valid scores. Do not tune on repeatedly inspected holdout as if independent.
- [ ] Download licensed Harvard Dataverse dataset (DOI 10.7910/DVN/RSAYV5), verify exact schema/version, attribution and third-party data terms; validate pre-match rankings, player IDs, DOB if present, score and match-date fields.
- [ ] Test pre-match official ranking signal, age/career curves (DOB if available, otherwise reliable source), time-aware ranking/FRS blends; matched-sample coverage and chronological validation, calibration, log loss/Brier/accuracy.
- [ ] Examine ShuttleSet tactical annotations with verified licence and player/date alignment; report limited coverage, no causal or predictive claims from small samples. Only adopt if validated.
- [ ] Audit walkovers/retirements/administrative scores, check tournaments/tier mapping correctly, investigate legitimate contextual/news signals with historical evidence and uncertainty. Record negative results.
- [ ] Establish licensed, up-to-date input stream across all disciplines; current Harvard dataset singles only through 2025, older dataset through July 2026 has no repository licence label. Resolve rights for public derived outputs, particularly doubles.
- [ ] Live ratings/rankings from dated, deduplicated results; verified name/ID mapping and doubles pair/individual handling; clearly mark stale/inactive entities.
- [ ] Match predictions with probabilities, uncertainty/insufficient-history status and provenance. Actual tournament draw probabilities using validated pairwise model, exact calculation plus Monte Carlo verification; handle incomplete draw honestly.
- [ ] Prospective evaluation from new results only; archive pre-event predictions and outcomes, no hindsight corrections. FRS documentation: equations, model selection, failed alternatives, metrics, limitations and references.

## F. Backend, connectivity, cache, reliability

- [ ] One scheduled backend publishing pipeline, calendar and chess source updates coordinated, compact versioned device JSON, no competing commits or unbounded files.
- [ ] Explicit update cadence: known official calendar dates determine when to poll; more frequent during relevant events, infrequent in off-season, respect free API quotas and robots policies; successful empty responses not confused with errors.
- [ ] Nonblocking device UI while syncing (safe worker or bounded cooperative state machine); cancel/back while connecting, source-specific progress and retry/backoff, read cached data during failures.
- [ ] Visible last successful refresh per source; separate stale/empty/unavailable/no Wi-Fi; no pointless polling, duplicate writes or replacing good cache on failure.
- [ ] Test GitHub TLS, hotspot, offline, reconnect, eduroam when accessible (validate university CA and domain; no disabling certificate checks), clock recovery, UTC/date-only time zone semantics. UK default, optionally local time.
- [ ] Durable bounded caches, old schema migration, flash wear/storage limits, graceful insufficient space, offline boot, reset/power loss, safe invalid JSON handling.
- [ ] Automatic scheduled workflows actually enabled and verified; no paid API use without approval; backups and rollback path.
- [ ] Hand-over connection setup documented and accessible with actual network status and diagnostics; erase/change personal credentials before gift, don't disclose secrets in public code or logs.

## G. Power and Fred creature

- [ ] Adjustable brightness, idle/dim/always-on or sleep, sync frequency and time-zone settings; persist changes after restart.
- [ ] Measure baseline and revised battery drain with identical conditions; report real hours or measured drain, not estimated promises.
- [ ] Evaluate supported sleep modes, wake touch behaviour, RTC retention, background update scheduling, CPU/display/Wi-Fi duty cycle. Keep battery saver useful and test wake after long idle.
- [ ] Red panda pixel art: short power-on animation; occasionally peek up from the bottom when the display wakes from sleep/dim to fully on, then retreat. No permanent mascot or idle looping animation. Optional brief charging nibble and sleepy low-battery pose if appropriate, not persistent. Nonblocking, touch-safe, sparse animations with energy-aware cooldown; do not interrupt reading, training or syncing. Test wake and rendering cleanup. Remove the v0.8 static dashboard panda in the final design pass.
- [ ] Subtle battery personality: feeding/watering message, mild grumpiness only, one advisory per low-battery episode, dismissible, still allows critical controls.
- [ ] Birthday 17 May retained; occasional personalised comments including “what areee you doing” sparingly; source Easter eggs with Esmée's humour, menthol/cherry reference subtle, no jokes suggesting actual smoke damage, no grudge-heavy personality.
- [ ] “Fred not sentient… although I did try” / similar natural wording in source; avoid overdoing AI-sounding banter. No private WhatsApp messages in public repo.

## H. Final acceptance and gift handover

- [ ] Compile final firmware for actual M5Core2 board/library versions, flash and reboot; regression test all routes, touch targets, settings and old features.
- [ ] Validate active/off-season sports states, source failures, clock, timezone, charging, low battery, eco wake, connectivity and long idle; learning offline and after cache refresh, and completed-game engine analysis to personal puzzle to training feedback end-to-end.
- [ ] Check memory/flash use and repeated sync stability; test day rollover, birthday, invalid feed, network fallback, no saved history, stale FRS.
- [ ] Final source audit and documentation: README setup, architecture, data licences/attribution, FRS and chess mathematical notes and experiment tables, troubleshooting and maintenance. Explain remaining limitations honestly.
- [ ] Stop obsolete workflows, use consistent honest automation identity (not fred-bot); clean commit history only after backup and explicit approval for rewriting shared history.
- [ ] Confirm gift readiness: no developer Wi-Fi credentials or secret tokens exposed, simple recipient onboarding, functional offline experience. Hardware enclosure and battery replacement are deferred to Esmée's later physical work.
