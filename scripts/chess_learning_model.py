"""Fred adaptive learning research. Synthetic learners only; not a chess rating.
One independently verified primary motif per new puzzle. Assisted attempts, repeats
and game-based motif observations are not interchangeable with unaided first solves.
"""
import argparse
import json
import math
import random
from dataclasses import dataclass, field
from pathlib import Path

THEMES = ("fork", "pin", "skewer", "discoveredAttack", "doubleCheck",
          "hangingPiece", "backRankMate", "promotion", "underPromotion")
GRID = tuple(range(400, 3201, 25))
PRIOR_CENTER = 1800
PRIOR_SD = 500
SCALE = 400

def probability(skill, difficulty):
    return 1 / (1 + 10 ** ((difficulty - skill) / SCALE))

def normalise(weights):
    total = sum(weights)
    if not math.isfinite(total) or total <= 0:
        raise ArithmeticError("invalid posterior")
    return [w / total for w in weights]

def entropy(weights):
    return -sum(w * math.log(w) for w in weights if w > 0)

@dataclass
class Skill:
    weights: list = field(default_factory=lambda: normalise([
        math.exp(-0.5 * ((x - PRIOR_CENTER) / PRIOR_SD) ** 2) for x in GRID]))
    attempts: int = 0
    correct: int = 0

    def predict(self, difficulty):
        return sum(w * probability(a, difficulty) for a, w in zip(GRID, self.weights))

    def hypothetical(self, difficulty, success):
        return normalise([w * (p if success else 1-p)
                          for a, w in zip(GRID, self.weights)
                          for p in (probability(a, difficulty),)])

    def observe(self, difficulty, success):
        self.weights = self.hypothetical(difficulty, success)
        self.attempts += 1
        self.correct += int(success)

    def quantile(self, q):
        cumulative = 0.
        for ability, w in zip(GRID, self.weights):
            cumulative += w
            if cumulative >= q:
                return ability
        return GRID[-1]

    def information(self, difficulty):
        p = self.predict(difficulty)
        return max(0., entropy(self.weights) -
                   p * entropy(self.hypothetical(difficulty, True)) -
                   (1-p) * entropy(self.hypothetical(difficulty, False)))

@dataclass(frozen=True)
class Puzzle:
    id: str
    theme: str
    difficulty: int
    verified: bool = True

    def __post_init__(self):
        if not self.id or self.theme not in THEMES or not 400 <= self.difficulty <= 3200:
            raise ValueError("invalid puzzle")

@dataclass
class Review:
    streak: int
    due: int
    last_day: int

class Learner:
    def __init__(self):
        self.skills = {t: Skill() for t in THEMES}
        self.seen = {}
        self.review = {}
        self.assisted = 0
        self.last_day = -1

    def record(self, puzzle, day, solved, assisted=False):
        if type(day) is not int or day < 0 or day < self.last_day:
            raise ValueError("attempt days must be chronological")
        if type(solved) is not bool or type(assisted) is not bool:
            raise ValueError("invalid outcome")
        if not puzzle.verified:
            raise ValueError("unverified primary motif")
        if puzzle.id in self.seen and self.seen[puzzle.id] != puzzle:
            raise ValueError("puzzle identity changed")
        self.last_day = day
        fresh = puzzle.id not in self.seen
        self.seen[puzzle.id] = puzzle
        if assisted:
            self.assisted += 1
        if fresh and not assisted:
            self.skills[puzzle.theme].observe(puzzle.difficulty, solved)
        old = self.review.get(puzzle.id)
        # Repeated attempts within a day cannot inflate a review streak.
        if old is not None and old.last_day == day:
            if assisted or not solved:
                self.review[puzzle.id] = Review(0, day+1, day)
            return
        streak = (old.streak if old else 0) + 1 if solved and not assisted else 0
        delay = (1, 3, 7, 14, 30, 60)[min(streak, 5)]
        self.review[puzzle.id] = Review(streak, day+delay, day)

    def choose(self, bank, day, target=.70):
        if not 0 < target < 1:
            raise ValueError("target must be a probability")
        bank = [p for p in bank if p.verified]
        due = [p for p in bank if p.id in self.review and self.review[p.id].due <= day]
        if due:
            return min(due, key=lambda p: (self.review[p.id].due, p.id)), "review"
        new = [p for p in bank if p.id not in self.seen]
        if not new:
            return None, "none"
        # Allocate practice using conservative skill estimates, not uncorrected miss counts.
        # Information reward and success target are provisional design choices.
        def score(p):
            s = self.skills[p.theme]
            pred = s.predict(p.difficulty)
            weakness = (PRIOR_CENTER - s.quantile(.20)) / 800
            return -2 * abs(pred-target) + .25 * s.information(p.difficulty) + .20 * weakness
        return max(new, key=lambda p: (score(p), p.id)), "new"

def metrics(pairs):
    n = len(pairs)
    return {"n": n, "brier": sum((p-y)**2 for p,y in pairs)/n,
            "log_loss": -sum(y*math.log(max(p,1e-12)) +
                            (1-y)*math.log(max(1-p,1e-12)) for p,y in pairs)/n}

def simulate(seed=426, learners=30, train=180, test=90):
    rng = random.Random(seed)
    report = {}
    for scenario in ("matched", "drift_and_noise"):
        predictions = {k: [] for k in ("prior", "raw_theme_accuracy", "difficulty_aware")}
        errors = []
        coverage = []
        for i in range(learners):
            ability = {t: rng.randrange(1200, 2451, 100) for t in THEMES}
            model = Learner()
            for j in range(train+test):
                # Deliberately unequal exposure, independent of ability.
                t = rng.choices(THEMES, weights=range(1,10))[0]
                d = rng.randrange(1000, 2701, 100)
                truth = ability[t] + (150 if scenario == "drift_and_noise" and j >= train else 0)
                p = probability(truth, d)
                if scenario == "drift_and_noise":
                    p = .05 + .90*p
                y = rng.random() < p
                s = model.skills[t]
                if j >= train:
                    predictions["prior"].append((probability(PRIOR_CENTER,d), y))
                    predictions["raw_theme_accuracy"].append(((s.correct+1)/(s.attempts+2), y))
                    predictions["difficulty_aware"].append((s.predict(d), y))
                else:
                    model.record(Puzzle(f"{i}-{j}", t, d), j//10, y)
            for t, s in model.skills.items():
                truth = ability[t] + (150 if scenario == "drift_and_noise" else 0)
                errors.append(abs(s.quantile(.5)-truth))
                coverage.append(s.quantile(.05) <= truth <= s.quantile(.95))
        report[scenario] = {"metrics": {k: metrics(v) for k,v in predictions.items()},
            "ability_mae": sum(errors)/len(errors), "central_90pct_grid_interval_coverage": sum(coverage)/len(coverage)}
    # Separate adaptive-policy comparison: fresh attempt only, same learner/bank,
    # target difficulty and opportunity-normalised outcome. Not a learning-gain trial.
    bank = [Puzzle(f"{t}-{d}-{k}", t, d) for t in THEMES
            for d in range(1000, 2701, 100) for k in range(4)]
    results = {}
    for policy in ("random", "adaptive"):
        rng2 = random.Random(seed+1)
        model = Learner()
        true = dict(zip(THEMES, (1350, 2200, 1800, 1600, 2000, 1500, 2300, 2100, 1950)))
        chosen = []
        for j in range(100):
            fresh = [p for p in bank if p.id not in model.seen]
            p = rng2.choice(fresh) if policy == "random" else model.choose(fresh, j//10)[0]
            actual = probability(true[p.theme], p.difficulty)
            chosen.append((p.theme, actual))
            model.record(p,j//10,rng2.random()<actual)
        results[policy] = {"mean_abs_true_success_gap_from_0.7": sum(abs(p-.7) for _,p in chosen)/len(chosen),
                           "theme_counts": {t: sum(k==t for k,_ in chosen) for t in THEMES}}
    return {"synthetic_only": True, "seed": seed, "learners_per_scenario": learners,
            "train_per_learner": train, "held_out_per_learner": test,
            "frozen_holdout": report, "selection_demo": results}

def self_test():
    m = Learner()
    p = Puzzle("a","fork",1800)
    s = m.skills["fork"]
    before = s.predict(1800)
    assert abs(before-.5)<1e-9
    assert s.predict(1400) > s.predict(2200)
    assert s.information(1800)>0
    m.record(p,0,True)
    assert s.predict(1800)>before and s.attempts==1
    assert m.skills["pin"].attempts==0
    snapshot = s.weights[:]
    m.record(p,0,True)
    assert s.weights==snapshot and m.review["a"].streak==1
    q=Puzzle("b","fork",1800)
    m.record(q,1,True,assisted=True)
    assert s.weights==snapshot and m.assisted==1
    assert m.choose([p,q],2)==(q,"review")
    m.record(q,2,True)
    assert s.weights==snapshot
    assert m.choose([p,q],2)==(None,"none")
    try:
        m.record(Puzzle("c","pin",1800,False),3,True)
    except ValueError:
        pass
    else:
        raise AssertionError("unverified item accepted")
    try:
        m.record(p,0,False)
    except ValueError:
        pass
    else:
        raise AssertionError("future leakage")
    # Same correct proportion on harder puzzles should infer higher ability.
    easy,hard=Skill(),Skill()
    for _ in range(10):
        for result in (True,True,False):
            easy.observe(1300,result)
            hard.observe(2200,result)
    assert hard.quantile(.5)>easy.quantile(.5)
    assert abs(sum(hard.weights)-1)<1e-10
    print("Learning model tests passed.")

if __name__=="__main__":
    ap=argparse.ArgumentParser()
    ap.add_argument("--self-test",action="store_true")
    ap.add_argument("--output",type=Path)
    args=ap.parse_args()
    self_test()
    if args.output:
        report=simulate()
        print(json.dumps(report,indent=2))
        args.output.write_text(json.dumps(report,indent=2)+"\n")
        print("Synthetic research only; no personal ratings, validated learning gains or device changes.")
