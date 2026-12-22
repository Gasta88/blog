---
title: "Calibrating a model with fifteen labels"
date: 2027-01-06
project: "parkour_spotter"
type: "concept"
tags: ["calibration", "small-data", "ml"]
---

It took only fifteen hexagons rated by hand before deciding the annotation tool would do the rest. The scope document wanted 300. Somewhere between those two numbers sits the difference between "calibrated" and "I fitted a curve to my own mood on a Tuesday".

I would like to report that the curve is fine. Instead I tested it by hiding labels (one at a time, then half at a time) and watching which two settings the fit chose. One stayed stuck at the top of its allowed range; the other drifted once the data got small. Neither fixed the real problem: the model was scoring different features than the ones I had rated.

## What calibration means here

The weighted sum from [the last post]({{ '/2026/12/a-weighted-sum-is-a-model-too/' | relative_url }}) gives each hexagon a raw number. A sigmoid turns that into a 0–1 score: `1 / (1 + e^(−(raw − offset) × scale))`. The offset says where "meh" turns into "go there"; the scale says how steep the turn is. The defaults, 2.0 and 0.5, are numbers I picked by hand. Calibration is the attempt to let the labels pick them instead.

There is no gradient descent and no clever trick. [The calibration module](https://github.com/Gasta88/parkour_spotter/blob/25b1562c97648b30ca2a4236c9f8dcf771e2164a/services/api/app/scorers/calibration.py) tries offsets from 0 to 5 in steps of 0.25 and scales from 0.1 to 1.0 in steps of 0.05, computes mean squared error against the human ratings, and keeps the lowest pair. Two parameters, an objective I can explain to a friend, no mysterious optimiser doing something exciting. For tiny data that is the right shape of tool, provided the data is representative. That proviso is doing a lot of work.[^2]

The labels are fifteen seed rows in [seed-data.sql](https://github.com/Gasta88/parkour_spotter/blob/25b1562c97648b30ca2a4236c9f8dcf771e2164a/scripts/seed-data.sql)[^1], committed so a fresh clone runs end to end. I rated the spots 0–5 in the annotator; the file stores `human_score` between 0.02 and 0.95, which is what calibration reads. The annotator code ([spots.py](https://github.com/Gasta88/parkour_spotter/blob/25b1562c97648b30ca2a4236c9f8dcf771e2164a/services/annotator/app/routers/spots.py)) now copies the 0–5 rating straight into `human_score`.

Because a sigmoid is monotone, if the model ranks the wrong spot above the right one, offset and scale will never swap them back; they only move the line on the human scale.

## What changed between conditions

On all fifteen labels, the raw scores ran from 0 to 24.6, and eight of them sat above the offset's maximum allowed value of 5.0. The grid search returned offset 5.0 and scale 0.35, cutting the average error from 0.0804 to 0.0104. That sounds great until you notice the winning offset is the largest value the grid allows.

The error landscape is a valley with a wall: the best grid cell is unique, but 47 of the 378 cells are within 0.01 of it. Widening the search to offset 30 and scale 3.0 moved the best pair to 6.25 and 0.30, with error 0.0060. The wall was the edge of the search range, not the data.

![Fifteen labels and two sigmoid curves.]({{ '/assets/img/fig1-labels-vs-sigmoid.svg' | relative_url }})

*Figure 1 — The fitted curve sits on the top edge of the offset grid; Spearman stays at 0.95.*

Hide one label and refit: the offset is 5.0 in all fifteen refits. The scale moves between 0.30 and 0.40, nine fits pick the same pair as all fifteen labels, and only three distinct pairs appear. Error on the hidden label is typically 0.115, against 0.102 on the labels the fit saw — so the fit doesn't fall apart when one point disappears.

Splitting in halves is less polite. There are 6,435 ways to split fifteen items into seven and eight, and I fitted both sides of every split: 12,870 grid searches. The offset was 5.0 in 12,855 of them (99.9%), so it might as well have been nailed down. The scale was not: it ranged from 0.15 to 0.70, median 0.35, with the middle 80% between 0.25 and 0.50.

![Chosen scales across all half-splits.]({{ '/assets/img/fig4-halves-distribution.svg' | relative_url }})

*Figure 2 — All 6,435 splits, both sides. The offset stays pinned; the scale moves.*

What surprised me was the asymmetry. I expected both settings to wander and half-expected one to hit an edge. The edge part was right, but only for the offset: it never left 5.0 when I hid one label, and moved in only 15 of 12,870 half fits, because even the smaller halves still keep plenty of raw scores above 5. The scale moved only once the sample got small enough — staying within 0.30–0.40 with one label hidden, swinging across 0.15–0.70 with halves. I had also assumed the scale would hit an edge if the fit was unstable. It never touched either edge here; against real OSM features it hit the bottom edge instead. The search range shapes the answer more than the labels do.

That last sentence comes from a side check. The labels were rated against the hand-written `features` JSONB in the seed file, while `/analyze` scores cells from features extracted from OSM. I extracted the same 2 km Padova window and scored the same fifteen hexagons from what OSM returns. The raw range became −1.0 to 3.6: five hexagons had only private-access penalties, six had no features, and the grass field I rated 0.02 came back at 3.6. Grid search chose offset 1.25 and scale 0.10 — scale pinned to its minimum edge — with error 0.095 against the default's 0.160. Pearson moved from −0.22 to −0.19; Spearman stayed at −0.04, and the smoothed default scores still gave the +0.01 from the previous post. Calibration improved the level, not the ordering.

![OSM scores against the same fifteen labels.]({{ '/assets/img/fig5-osm-bridge.svg' | relative_url }})

*Figure 3 — OSM-extracted features for the same labels. Scale pins to the bottom edge; ranking stays negative.*

The fix for fifteen labels is three hundred labels, and labels need a tool. I built the tool. Two details go with me into the postmortem: the shipped `calibrate()` method asks for at least 30 samples, so fifteen never reach the grid search — it returns the defaults with `samples_used = 15` and MSE 0.0, a tidy way of saying "no calibration happened"; and new annotator rows save `human_score` as the 0–5 rating while seed rows use 0–1, which pins both grid edges and lands at MSE 5.3. Tool problems, not curve problems.

For now, a two-parameter grid search on fifteen points is sensitive to which fifteen you have and how many you keep. It is not wrong. It is just very confident about a small sample, which is the most human thing about it.

[^1]: The seed rows carry hand-written feature dictionaries; `RuleBasedScorer.calibrate()` reads the `features` column, not live OSM features. That is why the OSM bridge is separate.

[^2]: The loops use `while scale <= 1.0` with float addition. `0.1 + 0.05 × 18` lands just above 1.0, so the scale grid stops at 0.95: 378 pairs visited, not the documented 399.
