# Updating ratings a day at a time

Suppose a pair win a quarter-final in the morning and lose a semi-final that evening. If the archive gives us the date of each match but no start time, the order of two rows in a spreadsheet could decide how good we thought the pair were going into the semi-final.

The [rating model](FRS.md) makes the same compromise for everyone. It uses the ratings at the start of the day for every match that day, then updates them together. We lose a few hours of information when we happen to know the order. We also get the same answer if somebody sorts the spreadsheet.

## What has to survive a restart?

Replaying every match since the first one would work. The [incremental calculation](../research/badminton/frs_incremental.py) keeps the smaller set of numbers needed to carry on. For each part of the [ensemble](../research/badminton/frs_runtime.py) that includes the ratings, their uncertainty, when each side last played and the counts for players and partnerships.

The date on a saved state is the **next** day to process. A verified day without a match advances that date. A missing day doesn’t. The difference matters because an absent result can change every later rating.

The checkpoint records the model version, data source and identifiers needed to recognise repeated matches. A checksum detects damage. A separate fingerprint of the nine model files prevents a calculation from quietly resuming under different rules. The checkpoint contains no table of scores, names or dates of birth.

## Does it give the same answer?

The [tests](../tests/badminton/test_frs_incremental.py) play out the same fictional matches two ways. One calculation runs straight through. The other saves its state, starts again and reads the next day. They must agree on both the state and the forecasts across all five disciplines.

A repeat of the last accepted day makes no change. A correction is different. It requires replay from before the affected day. The tests also cover swapped sides, ambiguous duplicates, damaged files and interrupted writes.

A [singles study](FRS_RESEARCH.md#data-sources) can supply a separate historical starting point. It cannot establish doubles ratings or fill gaps in later results. Two sources may use different identifiers for the same player. The [source diagnostic](../research/badminton/frs_api_audit.py) checks the shape of a response, but it cannot establish identity or prove that a day is complete.
