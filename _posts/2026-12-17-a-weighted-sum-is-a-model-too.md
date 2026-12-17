---
title: "A weighted sum is a model too"
date: 2026-12-17
project: "parkour_spotter"
type: "decision"
tags: ["scoring", "baselines", "ml"]
---

Like any other person obsessed with automation, I wanted to sprinkle a little bit of "good ol' Machine Learning" into my project. The plan always said XGBoost. What actually shipped is a weighted sum I could have done in a spreadsheet. I've come round to thinking that was the right call. Not because simple is noble, but because a model without labels is a random number generator with good PR.

## The formula in plain words

Same tool from the last three posts: a point and a radius go in, scored H3 hexagons come out. Each cell receives the OpenStreetMap (OSM) features whose centres land inside it: counts of walls, steps, rails, playgrounds, parking, benches, fitness stations, bridges, rocks and sports pitches. Benches/blocks and fitness stations are the awkward pair: they only contribute a count. The [rule-based scorer](https://github.com/Gasta88/parkour_spotter/blob/1d1864c4b1c3c785c4a2b5e2ec7b429ccad4dff2/services/api/app/scorers/rule_based.py) turns that dictionary into a single number between 0 and 1 by using Python code.

Each category contributes a count term, and some add a log-scaled length or area (`L` in metres, `A` in m²):

| Category | Count weight | Length term (m) | Area term (m²) |
|---|---:|---|---|
| Walls | 1.0 | `0.05 × ln(1 + L)` | — |
| Steps | 1.0 | `0.05 × ln(1 + L)` | — |
| Rails / fences | 0.8 | `0.04 × ln(1 + L)` | — |
| Bridges | 0.9 | `0.04 × ln(1 + L)` | — |
| Playgrounds | 1.2 | — | `0.3 × ln(1 + A)` |
| Parking | 0.6 | — | `0.2 × ln(1 + A)` |
| Sports pitches | 0.7 | — | `0.3 × ln(1 + A)` |
| Rocks / stones | 0.8 | — | `0.15 × ln(1 + A)` |
| Benches / blocks | 0.5 | — | — |
| Fitness stations | 0.7 | — | — |

Three adjustments then apply, and a sigmoid squashes the total into 0–1:

| Adjustment | Formula |
|---|---|
| Diversity bonus | `× (1 + 0.3 × (categories / 10))` |
| Good-surface bonus | `× (1 + 0.15 × min(good surfaces / other categories, 1.0))` |
| Private access | `−1.0` per `access=private` or `access=no` feature |
| Sigmoid | `1 / (1 + e^(−(raw − 2) × 0.5))` |

For the good-surface bonus, `good surfaces` and `other categories` are counts of feature categories, and the ratio is capped at 1.0.

The diversity bonus is meant to let a cell with walls, steps and a rail beat one with five walls. With no features, raw is 0, so the score sits at `0.268941` rather than zero.[^1]

![From OSM features to one score per cell: counts, log lengths, log areas, diversity, surfaces, sigmoid, smoothing.]({{ '/assets/img/fig1-weighted-sum.svg' | relative_url }})

*Figure 1 — The whole scorer. Every number is hand-set; spatial smoothing runs after the sigmoid.*

The log terms are there so one 200-metre retaining wall doesn't outscore a compact plaza full of different features. A wall gets a flat 1.0 for existing, then `0.05 × ln(1 + L)` for its length. That makes the tenth metre worth less than the first: each extra metre contributes `0.05 / (1 + L)`, so the next metre on a 200 m wall adds less than 1% of what the first metre added. In the 2 km Padova window, 60 cells have measured wall length: the median wall is 52 m, the ninetieth percentile is 130 m, and the longest is 320 m. The longest wall earns 0.29 raw from length; the first metre alone earns 0.035 from length. Log scaling doesn't make length free, it just stops one very long wall from winning the argument by being long.

![The marginal value of the next metre of wall versus total wall length, with the 60 measured Padova wall lengths as ticks.]({{ '/assets/img/fig2-log-length.svg' | relative_url }})

*Figure 2 — Log scaling makes the next metre less valuable as the wall grows. Ticks are the 60 Padova cells with wall length in the 2 km window.*

Then there is the part that isn't a weighted sum at all. Each cell's score is blended with the mean of its six neighbours: `0.9 × own + 0.1 × neighbour mean`. This is where the hexagon choice from the first post finally shines: hexagons have six neighbours at one distance, so "the mean of the neighbours" means one thing everywhere. The [scorer pipeline](https://github.com/Gasta88/parkour_spotter/blob/1d1864c4b1c3c785c4a2b5e2ec7b429ccad4dff2/services/api/app/services/scorer_pipeline.py) has always done this, but the coefficient was 0.7 until the k-ring fix in [the last post]({{ '/2026/12/i-asked-for-5-km-and-got-120601-hexagons/' | relative_url }}), when it moved to 0.9 in [the same commit](https://github.com/Gasta88/parkour_spotter/commit/90632f099cb6611af876f9352cc7dede81521424). I'll admit that was tuned by eye. It is still the default, and it means a score is never only about the cell it is drawn in.

Before treating this as a baseline worth beating, I set `private_access_penalty` and `diversity_bonus` to 0, reran Padova, and predicted which three cells would move most before looking. I wrote the prediction down first, timestamped, using the code alone: the biggest movers should be the cells with the most private-access features, because that weight subtracts 1.0 per feature while diversity can only move a score by a few percent. Then I checked. At 2 km the rerun covered 4,921 cells: 1,305 went up, 1,388 went down, 2,228 did not move at all. The biggest rise was +0.60, the biggest fall −0.03. I got two of my three cells right. The winner was not the cell I picked first: at (45.4166, 11.8822), a cell with nine private-access features, two parking features and a step went from 0.03 to 0.63. Once the nine-point penalty was gone, the parking and the step were still standing. The cell I had picked first had 16 private-access features, with only parking as its other feature, and landed third at 0.50.

![Baseline scores against both-zeroed scores for all 4,921 Padova cells in the 2 km window. The three red dots are the actual top movers; the amber rings are the pre-registered guesses.]({{ '/assets/img/fig3-gate-movers.svg' | relative_url }})

*Figure 3 — Zeroing the penalty and the diversity bonus. Almost every large move is upward, and two of the three pre-registered guesses are in the top three.*

The diversity bonus seemed to be just decorative. Removing it lowers a cell's score by at most 0.03, and because it multiplies the whole raw sum (negative scores included) removing it can even push an already penalised cell up by a few thousandths. Only 63 cells in the window have more than one non-zero category; the maximum is three. The bonus proved ineffective. The histogram makes the same point from the other side: 4,122 of the 4,921 cells have no features at all, and sit near the empty-feature floor of 0.269 (Figure 4). The weighted sum is mostly summing nothing.

![Baseline score distribution for 4,921 Padova cells on a log scale, and the contribution breakdown of the largest mover.]({{ '/assets/img/fig4-score-distribution.svg' | relative_url }})

*Figure 4 — Most cells sit near the empty-feature floor of 0.269. The largest mover was built from a combined −9 penalty and three small positive terms.*

Radius did not change the story much. The same cell moved most at 5 km and 10 km (+0.73), but it sits outside the default 2 km window, so a like-for-like comparison across radii is not possible. If you rerun this at home, fix the radius before comparing winners.

## What a baseline buys you

It worked end to end on day one. More practically, it is the candidate generator for the annotator: you label cells the baseline suggests, not random ones. Labelling random cells in Padova would mostly label empty grass. And it is the number any learned model has to beat, which is the only reason to call it a baseline rather than "the scorer".

The alternative was XGBoost. But a supervised model trained without labels is the random number generator with good PR from the opening. It would also have needed the same hand-picked features anyway — what else would it train on? The choice was not between learned features and hand-crafted ones; it was whether to put a tree on top of features that had never been checked. In all honesty, every weight here is my parkour opinion encoded as a float, and nothing yet shows the opinions are right.

## What is still broken

What is still broken is contact with reality — and a hand-tuned model still needs some of it. My model had fifteen labels.

[^1]: With no features the raw sum is 0; `1 / (1 + e^(−(0 − 2) × 0.5)) = 0.268941`. The same number shows up as the floor in Figure 4.
