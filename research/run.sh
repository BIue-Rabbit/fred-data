#!/usr/bin/env bash
# One place for the exact command of every past experiment. usage: research/run.sh chess|badminton NAME TEMP_FOLDER
set -euo pipefail
cd "$(dirname "$0")/.."
sport=$1 name=$2 T=$3
out="$T/result"
mkdir -p "$out"
py=${PYTHON:-python}
c() { "$py" "research/chess/$1.py" "${@:2}"; }
b() { "$py" "research/badminton/$1.py" "${@:2}"; }
tests() { PYTHONPATH=research/badminton "$py" -m unittest discover -s tests/badminton -p "$1" -v; }
case "$sport/$name" in
  chess/coach-demo) c chess_coach --self-test --output "$out/coach-demo.txt" ;;
  chess/analyst-pack)
    c chess_analyst_pack --self-test --fixture-archive "$T/fixture.json"
    c chess_game_review --archives "$T/fixture.json" --user Example --max-games 2 --output "$T/review.json"
    c chess_analyst_pack --report "$T/review.json" --demo --output "$out/analyst-demo.txt"
    "$py" tests/chess/check_analyst_demo.py "$out/analyst-demo.txt" ;;
  chess/game-review) c chess_game_review --integration-test ;;
  chess/learning) c chess_learning_model --self-test; c chess_learning_model --output "$out/learning.json" ;;
  chess/learning-dynamic) c chess_learning_dynamic --self-test; c chess_learning_dynamic --output "$out/learning-dynamic.json" ;;
  chess/motifs) c chess_motifs --self-test; c chess_motifs --archive "$T/puzzles.csv.zst" --output "$out/motifs.json" ;;
  chess/openings) c chess_openings --self-test; c chess_openings --train "$T/2013-01.pgn.zst" --test "$T/2013-02.pgn.zst" --output "$out/openings.json" ;;
  chess/performance) c chess_performance --self-test; c chess_performance --train "$T/2013-01.pgn.zst" --test "$T/2013-02.pgn.zst" --limit 20000 --output "$out/performance.json" ;;
  chess/endgames) c chess_endgames --self-test; c chess_endgames --archive "$T/2013-02.pgn.zst" --output "$out/endgames.json" ;;
  chess/engine) c benchmark_chess_engine --output "$out/engine.json" ;;
  chess/human-games) c benchmark_chess_human "$T/2013-01.pgn.zst" "$T/2013-02.pgn.zst" --output "$out/human-games.json" ;;
  chess/mistakes) c chess_mistake_puzzles --self-test; c chess_mistake_puzzles --archive "$T/2013-02.pgn.zst" --output "$out/mistakes.json" ;;
  chess/mistake-yield) c research_mistake_yield --self-test; c research_mistake_yield --archive "$T/2013-01.pgn.zst" --deep-limit 12 --output "$out/mistake-yield.json" ;;
  chess/puzzles) c benchmark_chess_puzzles "$T/puzzles.csv.zst" --output "$out/puzzles.json" ;;
  badminton/advanced) b advanced_frs --self-test; b advanced_frs "$T/matches.csv" ;;
  badminton/age) b research_batch --self-test; b research_batch --age "$T/matches.csv" ;;
  badminton/context) b context_frs --self-test; b context_frs "$T/matches.csv" ;;
  badminton/glicko) tests test_glicko.py; b glicko_frs "$T/matches.csv" ;;
  badminton/history) b import_history "$T/matches.csv" ;;
  badminton/hybrid) tests test_hybrid.py; b hybrid_frs "$T/matches.csv" ;;
  badminton/licensed-singles)
    b frs_runtime --self-test; b frs_licensed --self-test
    "$py" -u research/badminton/frs_licensed.py --output "$T/licensed" && cp "$T/licensed/frs-licensed-report.json" "$out/" ;;
  badminton/margin) tests test_margin.py; b margin_frs "$T/matches.csv" ;;
  badminton/optimise) b optimise_frs "$T/matches.csv" ;;
  badminton/partnership) b partnership_frs --self-test; b partnership_frs "$T/matches.csv" ;;
  badminton/rally-refine) tests test_scoring_frs.py; b refine_rally --self-test; b refine_rally "$T/matches.csv" ;;
  badminton/scoring) tests test_scoring_frs.py; b scoring_frs "$T/matches.csv" ;;
  badminton/tournament) b tournament_frs --self-test; b tournament_frs --output "$out/tournament-demo.json" ;;
  badminton/validate) tests test_hybrid.py; b validate_frs --self-test; b validate_frs "$T/matches.csv" ;;
  *) echo "Unknown experiment: $sport $name" >&2; exit 2 ;;
esac
