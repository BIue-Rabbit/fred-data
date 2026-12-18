# FRS incremental research checkpoint — 19 December 2026

**Status:** implementation and synthetic regression tests; not an operational ranking. This is a focused additive patch to the uploaded `fred-data-main.zip` snapshot (SHA-256 `27382531ab2627db1325f7f35a27f91d5e48dbb6d1a1b2ef4d4259c44daaa1cb`). The licensed script in that snapshot matches the successful workflow revision (SHA-256 `fc5e78d504de0022eca582f053884eb2b12070166d8d1ceafabebaaa7f65dc54`).

## Deploy the code, not any private data

Merge the four files under scripts/ and the new workflow under .github/workflows/ into the existing repository. Only frs_runtime.py replaces an existing source file; the other files are new. No other workflows, published feeds, firmware, secrets or historical research results change. Use a branch or keep the current file as rollback. No scheduled job, write permission, package installation, historical data download or public result publication is introduced by this workflow.

After uploading, run **Actions → Fred Incremental FRS → Run workflow** on the branch that contains the files. Select **probe_api** for one free yesterday-results request using the existing BADMINTON_API_KEY secret. Paste only the aggregate diagnostic and test output into the private development conversation. Do not copy the key. If the key is missing or the API unavailable, the diagnostics fail without updating anything. A zero-match day is useful diagnostic evidence, but not proof that the nonempty response format works. Repeat on a tournament day if necessary, not in a tight loop.

## Why model state, not a match database

The existing frozen ensemble replays all days to produce state in each component and forecasts. A small optional initial-state argument and a consecutive-day update method now reuse the exact same equations, uncertainty drift, score likelihood and same-day grouping. No model parameters changed. Retrospective calibration/age results are preserved as research; neither enhancement is promoted. The private checkpoint stores only component means/variances, last dates, pair/player counts, aggregate provenance, a digest of the most recent batch and a bounded SHA-256 deduplication index of canonical match IDs. It does not retain result rows or player names/DOBs. Model code fingerprint and checkpoint checksum prevent silent incompatible or damaged restarts. The checksum is not cryptographic authentication; protect the checkpoint.

The provider's terms (20 Nov 2026) permit app/research/model use but prohibit republishing, bulk reconstruction and competing products. Its ID guide explicitly permits storing stable IDs for joins. See:
- https://badmintonapi.com/terms (sections 3–6)
- https://badmintonapi.com/documentation/ids
- https://badmintonapi.com/documentation/results-yesterday
- https://badmintonapi.com/documentation/responses

The audit calls only the documented free yesterday endpoint, avoids redirects, enforces TLS via the standard library, caps the response, and emits counts only. The API does not guarantee complete/correct data. Its player IDs are opaque and distinct from Dataverse IDs; never assume name equality or equal-looking IDs is a reliable cross-source match. Metadata can lack date/pagination, results can lack IDs or have unsupported score semantics, and a response can be empty in the off-season. The audit never applies data or makes a completeness assertion. It ignores odds entirely. No automated scraping or bulk archival collection.

## Local private commands (Mac/Linux, Python 3.12)

Use a fresh private directory **outside** the Git repository; the CLI refuses files inside repositories. Run from repository root:

    python3 scripts/frs_runtime.py --self-test
    python3 -m unittest discover -s scripts -p test_frs_incremental.py -v

Optional isolated cold-shadow smoke test, not a rating seeded with history:

    mkdir -m 700 "$HOME/fred-frs-private"
    python3 scripts/frs_incremental.py --state "$HOME/fred-frs-private/shadow.json" init-shadow --as-of 2024-01-01
    python3 scripts/frs_incremental.py --state "$HOME/fred-frs-private/shadow.json" status

Initialising from the pinned CC BY 4.0 singles dataset is a separate one-time replay. It uses the previously verified dataset download and adapter, retains only model state, scope and aggregate provenance, and stops on inadequate schema/coverage. It needs the pinned research dependencies in test_frs_licensed.yml. The API terms and underlying historical-source rights must continue to be respected. Do not run while the local chess job is using compute unless explicitly wanted; this is NOT needed for the next diagnostic. The real bootstrap has not been run as part of this patch.

    python3 scripts/frs_incremental.py --state "$HOME/fred-frs-private/seed.json" bootstrap-licensed

The historical state is MS/WS only, exclusive cutoff 2026-01-01. It reflects the accepted historical dataset, not proof of complete coverage of all tournaments. It cannot be described as current. A cold-shadow checkpoint supports all five model structures but has no historical doubles seed and is also not publishable. The missing 2026 period has not been bridged; the program refuses a jump to December 2026. A permitted gap source and reviewed date/ID mapping are separate prerequisites. Do not invent empty days to bypass this safeguard.

## Reviewed day interface

For a private, independently verified complete, canonical day batch, this is a fictional example using a cold-shadow checkpoint:

    {
      "schema": 1,
      "date": "2024-01-01",
      "source": "synthetic example",
      "complete": true,
      "identity_verified": true,
      "matches": [{
        "id": "test_match_1", "discipline": "MS",
        "event": "test_event", "round": "r32",
        "a": ["test_player_1"], "b": ["test_player_2"],
        "winner": 1, "games": [[21,17],[21,18]]
      }]
    }

Save only the synthetic example to a local test file, then:

    python3 scripts/frs_incremental.py --state "$HOME/fred-frs-private/shadow.json" apply /path/to/fixture.json

For a real batch, the attestations must be true based on documented source/coverage and identity reconciliation; no automatic API-to-batch conversion yet. Event/round and canonical match IDs must be stable; score orientation is side A/B, winner is 1/2; nonstandard formats, walkovers and retirements must not be supplied. The caller must handle source corrections and administrative exclusions explicitly before attesting. Historical player IDs are in the dv: namespace (distinct from API IDs). New players require explicit identity evidence. Source corrections need the previous checkpoint and reviewed replay; keep a private dated checkpoint backup before important updates. Atomic replace, lock, temp readback, file and directory fsync reduce partial-write/racing risk. An error after the replace but during directory fsync can have committed; check the status before retrying. Identical finalised day is idempotent; changed day, gaps, cross-day duplicate canonical IDs after the initial seed, conflicting same-day IDs and possible duplicate fixtures are rejected. The historic seed does not contain a full deduplication index, so the validated exclusive date cutoff and correct source dates are essential. Empty verified day advances age/drift time without inventing match outcomes.

## Evidence and remaining gates

Local Python 3.12.5 runtime self-test and 11 incremental fixture tests passed (including historical seed namespace/cutoff and exact uninterrupted-vs-restored state/forecast parity across MS/WS/MD/WD/XD, same-day batching, empty day, duplicate/conflict, orientation, chronology, invalid score/winner, discipline, corruption, simulated failed replacement, concurrency, model version, and aggregate API fixture). Additional local regressions passed: 8 baseline FRS, 8 hybrid, and 7 scoring tests; feed and news self-tests passed. The existing network test_badminton.py could not run locally because the GitHub API secret is unavailable. No real bootstrap, live API request, GitHub workflow, or physical test was performed here. No current FRS ranking or prospective accuracy claim. Next: review the API diagnostic, resolve canonical identity linkage and missing 2026 results, validate end-to-end live inputs, then implement private scheduled state updates and genuine pre-match forecast archive with matched baselines. Only expose compact permitted derived output after validation. Preserve the baseline 2024–25 retrospective results and the mathematical model documentation separately.

Chess analysis remains untouched. Restore the original frs_runtime.py from the supplied source snapshot and remove the added files to roll back this patch.
