# What else helps predict a badminton match?

A pair can be new even when both players have been on the circuit for years. The [partnership model](../research/badminton/partnership_frs.py) asks how much we can carry over from their other partnerships. The [rally model](../research/badminton/scoring_frs.py) asks how a small edge on each point changes the chance of winning the match.

The [ensemble](../research/badminton/frs_runtime.py) combines probabilities from several models. The [first comparison](FRS.md) explains the score model that forms one part of it.

## Which additions helped?

The table shows mean log loss for 2022 and 2023. Lower is better. The extra models used 2019–2021 for fitting, but some settings in the original ensemble had already been chosen using results through 2023. The comparison is useful for spotting patterns, but the test years influenced the original model.

| Discipline | Ensemble | Calibration | Career/form/stage | Gradient boosting | Latent matchup |
|---|---:|---:|---:|---:|---:|
| MS | .586130 | .585187 | .587513 | .590827 | .586498 |
| WS | .463382 | .463530 | .464978 | .469574 | .463090 |
| MD | .553966 | .553930 | .558029 | .561354 | .553956 |
| WD | .456749 | .457752 | .458706 | .464508 | .457195 |
| XD | .497606 | .497033 | .499470 | .499996 | .497269 |

The differences are small. Calibration helped a little in men’s singles and hurt a little in women’s doubles. Gradient boosting was worse in all five disciplines. There was little evidence to justify a more complicated model.

There are other reasons to be cautious. The career model missed the major-event status of a historical tournament category. The score audit found 1,845 non-standard or invalid records before 2024 and three possible administrative scores of 21–0, 21–0. A score alone cannot establish a walkover. Those rows stayed in this comparison.

The [age experiment](../research/badminton/research_batch.py) used unique, exact English-name matches with a date of birth precise to the day. It fitted a logistic correction with a ridge penalty on 2019–2021 and compared forecasts for the same matched players in 2022–2023. Players with public biographies are a selective sample, and even an exact name match can identify the wrong person.

## From a match to a tournament

Suppose a pair have reached a final. They have a 70% chance against one possible opponent and a 40% chance against the other. If the second semi-final is evenly balanced, their chance of winning the title from here is 55%.

The [draw calculation](../research/badminton/tournament_frs.py) works up a fixed knockout bracket in just this way. If $a_i$ is the probability of reaching this round from one half of a draw, and $b_j$ is the corresponding probability for each possible opponent from the other half, then

$$
P(i\text{ advances}) = a_i \sum_j b_j P(i\text{ beats }j).
$$

The example uses fictional entrants. A separate simulation plays the tournament 20,000 times as a check. The calculation allows byes and assumes fixed match probabilities, conditional independence and no reseeding. An exhausting semi-final has no effect on the next match in this model.

## Data sources

- [Historical BWF match data](https://github.com/SahilMotyar/bwf-match-data) supplied the original comparison. The [study](FRS.md#historical-data-and-experimental-protocol) records the exact snapshot.
- Sun and Zhang’s [international singles dataset](https://doi.org/10.7910/DVN/RSAYV5), Harvard Dataverse, version 3.0, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), supplied a [separate singles study](../research/badminton/frs_licensed.py). It checks identities, dates and scores and reports aggregate comparisons. See the [accompanying paper](https://doi.org/10.1038/s41597-026-08408-4).
- The age study used [Wikidata](https://www.wikidata.org/) structured data (CC0). A current profile cannot establish what information was available on the day of a match.
