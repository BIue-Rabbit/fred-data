# The Fred Rating System (FRS)

Two pairs win in straight games. One wins 21–10, 21–15. The other wins 22–20, 22–20. The winners took 42 of 67 points in the first match and 44 of 84 in the second. How much of that difference should carry over to the next match?

I started with Elo, added the margin of victory, then asked how certain I could be about each side’s strength. You can [follow the calculation](../research/badminton/hybrid_frs.py), [skip to the results](#5-evaluation) or see [what changed in later experiments](FRS_RESEARCH.md).

Each discipline has its own ratings. In this comparison a doubles pair has one rating together. Change partners and you have a new pair. The model estimates the chance of winning a match. BWF world ranking points serve a different purpose.

## Historical data and experimental protocol

The study used `matches.csv` from [the historical BWF match archive](https://github.com/SahilMotyar/bwf-match-data). The file can change over time. The snapshot used here has this SHA-256 digest.

`1bde0fec9329976d693b29ad3ccd888e4e2e4553cd65c5afc50a6442ad84b8ea`

- 104,939 accepted unique matches; 208 duplicate rows; zero rejected rows.
- 16 January 2007 to 5 July 2026.
- Earlier than 2019: initial rating history; 2019–2023: configuration selection by mean log loss; January 2024–July 2026: retrospective test period.
- All forecasts on a calendar day use ratings frozen before that day's outcomes. After all forecasts for that day, all observations are applied simultaneously. This avoids inventing unavailable within-day match order.
- Test metrics include only matches in which both players or exact pairs have completed at least five previous matches. Ineligible matches still update ratings. The same eligible observations are used for each model.
- Players are identified by canonicalised historical names; duplicates are keyed by date, discipline, tournament, round and sides. Name aliases and collisions remain possible.
- Scores provide point share only for records with valid completed standard best-of-three games and an agreeing winner; missing or conflicting scores use winner-only updates.

The match archive stays with its publisher. The tables below report aggregate results for men’s singles (MS), women’s singles (WS), men’s doubles (MD), women’s doubles (WD) and mixed doubles (XD).

## 1. Baseline: tuned Elo

Let `y` be 1 for a win and 0 for a loss. The probability of a win for rating difference `x` and scale `s` is

$$
P_s(x)=\frac{1}{1+10^{-x/s}}.
$$

At scale 400, an Elo update for one match is

$$
R_i' = R_i + K(y-P_{400}(R_i-R_j)).
$$

The opponent receives the opposite increment. FRS batches all increments by calendar day and starts each entity at rating 1500. The comparison tunes the learning rate $K$ on the same years as the other models.

## 2. Margin-adjusted Elo

For a complete score, let $q$ be the fraction of total points won by the rated side. The update combines the result and the point share, each measured against its expectation.

$$
R_i'=R_i+K\left((1-w)(y-P_{400}(x))+w(q-P_s(x))\right).
$$

If the score is unavailable use w = 0 for that observation. This makes a decisive victory contribute more score evidence than a narrow victory, while allowing for opponent strength. The points come from the same match, so they provide only partial extra evidence.

## 3. Modified Glicko-2

The comparison also uses a Glicko-2 variant that maintains a rating, rating deviation (RD) and volatility, following the general structure described in [Mark Glickman's Glicko-2 specification](https://www.glicko.net/glicko/glicko2.pdf). Our comparison uses daily periods, probability attenuation by both players' deviations, inactivity inflation, RD capped at 350 and volatility capped at 0.20 in Glicko's internal scale. It is therefore not a claim about the performance of every possible or canonical Glicko-2 implementation.

## 4. Selected model: uncertainty-aware score hybrid

FRS models each entity with a mean ability mu and marginal variance v on the Elo scale. A new entity starts at (1500, 350²). Each playing day adds process variance; if the elapsed number of calendar days since its last playing day is delta, use

$$
v^- = \min(350^2,\,v + d^2\max(1,\Delta)).
$$

For a previously unseen entity the implementation starts at the variance cap. This random-walk-inspired uncertainty inflation allows ratings to respond faster after inactivity. The process parameter d has units of Elo points per square-root day.

For entities i and j, the win probability is the following symmetric logistic-normal approximation:

$$
p_{ij}=\operatorname{logistic}\left(
\frac{a_0(\mu_i-\mu_j)}{\sqrt{1+\pi a_0^2(v_i^-+v_j^-)/8}}
\right),\qquad a_0=\frac{\ln 10}{400}.
$$

Higher uncertainty therefore pulls a prediction towards 0.5. All calculations use the same pre-day rating snapshot. The implementation uses bounded exponents for numerical stability.

### Approximate posterior update

For each observation of entity i against opponent j, define

$$
a=\frac{a_0}{\sqrt{1+\pi a_0^2v_j^-/8}},\quad
b=\frac{b_0}{\sqrt{1+\pi b_0^2v_j^-/8}},\quad
b_0=\frac{\ln 10}{s}.
$$

Let x = mu_i - mu_j, p = logistic(ax), and r = logistic(bx). For a valid score, approximate gradient G and information H are

$$
G=(1-w)a(y-p)+8wb(q-r),
$$

$$
H=(1-w)a^2p(1-p)+8wb^2r(1-r).
$$

For a missing or invalid score, set w = 0. Aggregate these quantities over a day's matches and apply a single diagonal Gaussian / quasi-likelihood update:

$$
v_i' = \left((v_i^-)^{-1}+\sum H\right)^{-1},\qquad
\mu_i' = \mu_i+v_i'\sum G.
$$

This is an approximate information-based update, not exact Bayesian inference. In particular it ignores posterior covariance between entities, treats an opponent's uncertainty through an approximate slope and uses an effective strength of 8 for point-share evidence. That constant is a modelling choice, not a count of statistically independent rallies. Match outcomes and scores are correlated, so neither their weighted blend nor the resulting rating variance should be interpreted as a fully calibrated Bayesian posterior.

### Frozen configuration

| Discipline | d | w | Point scale s |
|---|---:|---:|---:|
| Men's singles | 7 | 0.75 | 2400 |
| Women's singles | 7 | 0.25 | 2400 |
| Men's doubles | 7 | 0.50 | 2400 |
| Women's doubles | 7 | 0.25 | 2400 |
| Mixed doubles | 7 | 0.50 | 2400 |

Each discipline used the same search protocol: 6 Elo, 32 margin-Elo, 3 daily-Glicko and 21 hybrid configurations. The [comparison script](../research/badminton/hybrid_frs.py) gives the full grid and selection rule. The final audit freezes these settings and does not tune on test rows.

## 5. Evaluation

For n eligible forecasts, with prediction p and observed result y:

$$
\mathrm{Brier}=\frac{1}{n}\sum_{i=1}^{n}(p_i-y_i)^2,
$$

$$
\mathrm{LogLoss}=-\frac{1}{n}\sum_{i=1}^{n}
[y_i\ln p_i+(1-y_i)\ln(1-p_i)].
$$

The implementation floors the observed-outcome probability at 10^-15 before taking the logarithm. Lower values are better. Accuracy is the fraction of correctly selected winners, counting a 0.5 forecast as half a correct prediction. Log loss was the primary selection criterion because it assesses probability quality rather than only the predicted winner.

### Retrospective test metrics (2024–July 2026)

| Discipline | Model | Matches | Log loss | Brier | Accuracy |
|---|---|---:|---:|---:|---:|
| MS | elo | 3,626 | 0.606407 | 0.209719 | 66.27% |
| MS | margin | 3,626 | 0.599212 | 0.206778 | 66.80% |
| MS | glicko | 3,626 | 0.610637 | 0.210298 | 66.82% |
| MS | hybrid | 3,626 | 0.585250 | 0.201049 | 67.93% |
| WS | elo | 3,091 | 0.503899 | 0.167286 | 74.80% |
| WS | margin | 3,091 | 0.499877 | 0.166074 | 75.28% |
| WS | glicko | 3,091 | 0.503629 | 0.167055 | 74.86% |
| WS | hybrid | 3,091 | 0.492963 | 0.163490 | 75.51% |
| MD | elo | 2,302 | 0.572080 | 0.194503 | 70.42% |
| MD | margin | 2,302 | 0.567306 | 0.192959 | 70.42% |
| MD | glicko | 2,302 | 0.561336 | 0.189788 | 71.42% |
| MD | hybrid | 2,302 | 0.547141 | 0.185089 | 71.33% |
| WD | elo | 1,799 | 0.491874 | 0.161575 | 75.65% |
| WD | margin | 1,799 | 0.486760 | 0.160293 | 76.21% |
| WD | glicko | 1,799 | 0.460664 | 0.150406 | 78.43% |
| WD | hybrid | 1,799 | 0.456276 | 0.148422 | 79.04% |
| XD | elo | 2,035 | 0.537698 | 0.180103 | 72.97% |
| XD | margin | 2,035 | 0.527630 | 0.176600 | 73.96% |
| XD | glicko | 2,035 | 0.518796 | 0.172532 | 74.59% |
| XD | hybrid | 2,035 | 0.508853 | 0.169085 | 75.68% |

### All disciplines, weighted by eligible match count

| Model | Matches | Log loss | Brier | Accuracy |
|---|---:|---:|---:|---:|
| elo | 12,853 | 0.548697 | 0.185362 | 71.44% |
| margin | 12,853 | 0.542536 | 0.183230 | 71.94% |
| glicko | 12,853 | 0.540540 | 0.181863 | 72.43% |
| hybrid | 12,853 | 0.526083 | 0.176731 | 73.14% |

The hybrid reduces pooled log loss by about 4.12% relative to tuned daily Elo, and has the lowest aggregate log loss and Brier score in all five disciplines. It is not always the most accurate classifier (e.g. men’s doubles accuracy is slightly lower than modified Glicko-2).

### Year-by-year log loss

| Discipline | Year | Matches | Elo | Margin | Glicko | Hybrid |
|---|---|---:|---:|---:|---:|---:|
| MS | 2024 | 1,460 | 0.602003 | 0.594980 | 0.604949 | 0.578570 |
| MS | 2025 | 1,496 | 0.607151 | 0.600473 | 0.612207 | 0.587361 |
| MS | 2026 | 670 | 0.614340 | 0.605619 | 0.619527 | 0.595090 |
| WS | 2024 | 1,198 | 0.507244 | 0.501495 | 0.499224 | 0.488482 |
| WS | 2025 | 1,278 | 0.484734 | 0.483047 | 0.491775 | 0.482957 |
| WS | 2026 | 615 | 0.537206 | 0.531701 | 0.536841 | 0.522484 |
| MD | 2024 | 868 | 0.561529 | 0.555615 | 0.547022 | 0.534027 |
| MD | 2025 | 1,011 | 0.578067 | 0.572586 | 0.568936 | 0.553101 |
| MD | 2026 | 423 | 0.579422 | 0.578679 | 0.572544 | 0.559808 |
| WD | 2024 | 665 | 0.497130 | 0.489181 | 0.477162 | 0.471566 |
| WD | 2025 | 780 | 0.478445 | 0.475861 | 0.442063 | 0.440891 |
| WD | 2026 | 354 | 0.511593 | 0.506225 | 0.470656 | 0.461452 |
| XD | 2024 | 800 | 0.526498 | 0.518781 | 0.510335 | 0.503496 |
| XD | 2025 | 814 | 0.531029 | 0.520603 | 0.511118 | 0.501624 |
| XD | 2026 | 421 | 0.571877 | 0.558031 | 0.549722 | 0.533011 |

2026 is incomplete (through 5 July).

### Paired uncertainty intervals

Positive values mean the hybrid reduces log loss. The audit uses 3,000 circular moving-block bootstrap resamples of three consecutive calendar months, preserving paired match comparisons. These percentile intervals describe historical differences, not independent confirmation or adjusted significance tests.

| Discipline | Reference | Difference | 95% interval |
|---|---|---:|---|
| MS | elo | 0.021157 | [0.015289, 0.026455] |
| MS | margin | 0.013963 | [0.011328, 0.017046] |
| MS | glicko | 0.025387 | [0.015165, 0.035075] |
| WS | elo | 0.010936 | [0.004112, 0.018445] |
| WS | margin | 0.006914 | [0.001408, 0.012955] |
| WS | glicko | 0.010666 | [0.006422, 0.015557] |
| MD | elo | 0.024939 | [0.019005, 0.031221] |
| MD | margin | 0.020165 | [0.014822, 0.025745] |
| MD | glicko | 0.014195 | [0.007982, 0.020993] |
| WD | elo | 0.035599 | [0.024926, 0.045736] |
| WD | margin | 0.030484 | [0.020152, 0.041528] |
| WD | glicko | 0.004388 | [-0.000801, 0.009709] |
| XD | elo | 0.028845 | [0.022349, 0.036762] |
| XD | margin | 0.018776 | [0.013088, 0.025694] |
| XD | glicko | 0.009943 | [0.002707, 0.017517] |

Every interval against tuned Elo and margin Elo is positive; all except women’s doubles are positive against the modified Glicko comparison. The women’s doubles interval crosses zero.

### Men’s singles calibration

| Forecast confidence bin | Matches | Mean forecast confidence | Observed favourite win frequency |
|---|---:|---:|---:|
| 50–60% | 1,094 | 54.94% | 53.38% |
| 60–70% | 1,093 | 64.87% | 64.41% |
| 70–80% | 868 | 74.72% | 75.92% |
| 80–90% | 442 | 84.40% | 89.82% |
| 90–100% | 129 | 93.23% | 92.25% |

Forecasts at 84.4% mean confidence were correct about 89.8% of the time in the 80–90% bin. Calibration is imperfect. Restricting to men's singles forecasts at least 80% confident gives 516 correct out of 571 matches (90.37%). Such groups are defined by the hybrid's pre-match confidence; other models are evaluated on the same groups.

## 6. What the results tell us

- The 2024–2026 period has been examined repeatedly during development. The comparison is retrospective. A prospective test would need new matches and forecasts recorded before play.
- Bootstrap intervals only approximately account for temporal and tournament dependence; multiple comparisons are unadjusted.
- Ratings represent historical performance, without injury, venue, fatigue, detailed rally data or changed partnerships. An exact partnership with little history should be marked provisional.
- Five prior matches is an evaluation inclusion threshold, not a guarantee of rating reliability. Early/unseen opponents and incomplete data can reduce forecast reliability.
- This study stops on 5 July 2026. It cannot tell us the current ratings.
- Player names are not reliable universal identifiers. Two people can share a name and one player can appear under several spellings.
- No proof has been established that the model outperforms official BWF rankings or other external prediction systems. The comparison is limited to the four implemented model families and searched configurations.
- Scores are not assumed independent; the hybrid is a pragmatic approximate model, not an exact posterior inference or a causal explanation.

## 7. Reproducing the results

The [validation script](../research/badminton/validate_frs.py) checks the hash of the historical file, replays the forecasts and compares the aggregate figures with the recorded run. The [model comparison](../research/badminton/hybrid_frs.py) contains the original parameter search. The [tests](../tests/badminton/test_hybrid.py) use small examples that need no match archive.

The [later ensemble](FRS_RESEARCH.md) adds a rally model and, in some disciplines, information about the two partners. Its results are separate from the FRS 1.0 comparison above. The [incremental calculation](FRS_INCREMENTAL.md) shows how the ensemble can pick up from the previous day.
