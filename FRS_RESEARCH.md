# Further FRS research

Companion to FRS.md. This is a research log, not a claim that every explored model belongs in production.

## Ensemble extensions (2022–2023 diagnostic)

The existing probability ensemble was compared against linear calibration, career experience/form/stage, gradient boosting and a learned antisymmetric latent matchup correction. All used 2019–2021 for fitting and 2022–2023 for diagnostic comparison, but the constituent model parameters had previously been tuned on 2019–2023. Thus this is not an independent holdout.

Mean log loss (lower is better):

| Discipline | Ensemble | Calibration | Career/form/stage | Gradient boosting | Latent matchup |
|---|---:|---:|---:|---:|---:|
| MS | .586130 | .585187 | .587513 | .590827 | .586498 |
| WS | .463382 | .463530 | .464978 | .469574 | .463090 |
| MD | .553966 | .553930 | .558029 | .561354 | .553956 |
| WD | .456749 | .457752 | .458706 | .464508 | .457195 |
| XD | .497606 | .497033 | .499470 | .499996 | .497269 |

Retain the ensemble. Small improvements have not been independently established. The Grade 1 historical tier was not recognised as major by the career feature. Score audit found 1,845 nonstandard or invalid records and three possible double-21–0 administrative scores before 2024; neither establishes a walkover. Records were not excluded in this experiment.

## Age

The age experiment uses public Wikidata statements with day precision and unique exact English-name matches only. It excludes unmatched names and implausible ages, fits a ridge-regularized logistic correction to the frozen ensemble on 2019–2021, and evaluates on the same matched population in 2022–2023. Coverage and selection bias matter: public profiles disproportionately describe prominent athletes. No individual ages are published.

## Further external data

- Hou et al., *Early Bloomer and Future Master: Getting to the Top of the Modern Badminton World*, Applied Sciences (2024), https://doi.org/10.3390/app14072894. Career trajectories and official ranking archive.
- Sun and Zhang, *A relational dataset of international badminton singles matches with ranking and Elo measures, 2006–2025*, Scientific Data (2026), https://doi.org/10.1038/s41597-026-08408-4. Promising pre-match rankings dataset; download and dataset licence not yet verified.
- Historical ranking archive: https://github.com/raywan/bwf-data (coverage and licence audit pending; incomplete archive).
- Wang et al., *ShuttleSet: A Human-Annotated Stroke-Level Singles Dataset for Badminton Tactical Analysis*, https://arxiv.org/abs/2306.04948 and https://github.com/wywyWang/CoachAI-Projects/tree/main/ShuttleSet. 44 matches and 27 players. Too small to establish general style-based predictions without more data; inspect available annotation files and chronology first, no video downloads.
- Badminton API historical rankings require a paid plan; no costs are authorized for this project: https://badmintonapi.com/pricing.
- Wikidata SPARQL public endpoint: https://query.wikidata.org/; structured data CC0. Exact name joins can still misidentify an athlete, and current Wikidata coverage is not a historical snapshot.

## News

Use dated headline links with explicit provenance. BWF URL dates are less reliable than publisher metadata timestamps, and are display-only. Injury/withdrawal keywords are review candidates, not verified diagnoses or automatic rating adjustments. Respect robots and HTTP denial, and never replace news with an empty result. Historical backtesting is still blocked until a dated, attributable news archive can be established.

## Tournament probabilities

For a fixed knockout bracket, each subtree has a distribution over its possible winners. If entrant i has probability a_i of emerging from the left subtree, and j has probability b_j of emerging from the right, the probability of i progressing is

P(i progresses) = a_i * sum_j b_j * P(i beats j).

The reciprocal expression applies to right-side entrants. Recursively combine these distributions to calculate exact stage and title probabilities. A second 20,000-run Monte Carlo implementation checks the calculation. Byes advance without playing; duplicate IDs and missing head-to-head probabilities are rejected. The demo uses fictional entrants only. A real prediction needs a verified draw and complete, pre-tournament FRS pair probabilities. This assumes fixed match probabilities and conditionally independent results, not evolving fatigue/injury or reseeding.

Prospective validation and data publication rights remain pending. No new model is automatically promoted by the research jobs.
