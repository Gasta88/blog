---
title: "parkour_spotter: three weeks to build, three hundred labels to finish"
date: 2027-02-17
project: "parkour_spotter"
type: "postmortem"
tags: ["postmortem", "side-projects", "ml"]
---

I built a working parkour-spot finder in three weeks and then didn't touch it for six months. That isn't a tragedy, but it is a pattern, and this blog exists partly to stop me pretending the pattern isn't there. So here's an honest autopsy, with the cause of death written down before I rationalise it.

The first outline for this post said the data was the blocker. The repo disagrees. OpenStreetMap loaded fine in Padova and Hamburg; you can see the Padova load in the database, 60,866 points, 64,563 line features and 140,466 polygons, with a hash and a `data_version` in every API response. The blocker was **labels**: fifteen seed rows against a 300-plus target for Phase 2. That is a less dramatic cause of death, and a much more useful one.

## Three weeks

Git remembers the three weeks better than I do. The scaffold went in on 5 May. The OSM loader with data versioning arrived on 6 May; feature extraction and H3 aggregation on 9 May; the rule-based scorer with calibration the same evening and the next day. Database models followed on 10–11 May, the fifteen seed annotations on 12 May. The 120,601-hexagon fix is 13 May ([that post]({{ '/2026/12/i-asked-for-5-km-and-got-120601-hexagons/' | relative_url }})). Hamburg scoring, Street View links and the annotator service landed on 15 May. The last feature commit is an annotator bug fix on 25 May.

That is thirty commits across twenty-one calendar days, nine of them active days, mostly on a laptop after work: twenty-four of the thirty commits fall outside nine-to-six, and eight fall on a weekend. By the end of it the repo held sixty-eight files and 7,291 lines. Three weeks is accurate; three weeks of evenings is more accurate.

![Timeline of commits and labels]({{ '/assets/img/fig1-timeline.svg' | relative_url }})

*Figure 1 — Thirty commits in twenty-one days, then 178 days with no commits at all. The label count stays at fifteen for the whole line.*

What worked was the end-to-end slice. A coordinate goes in; scored hexagons come out; clicking one opens Street View; the whole thing ran on a €5-a-month VPS budget. It was reproducible in the small ways that matter: the OSM extract is hashed, the hash is stored, and the API returns the data version with the scores. The weighted sum was a baseline anyone could explain ([the weighted-sum post]({{ '/2026/12/a-weighted-sum-is-a-model-too/' | relative_url }})), the calibration grid search could be sketched on a napkin ([the calibration post]({{ '/2027/01/calibrating-a-model-with-fifteen-labels/' | relative_url }})), and Phase 1 was useful even with no Phase 2: you could open the map, pick a high-scoring cell and go and look at it. The project was not a failure at finding candidates. It was a failure at turning candidates into training data.

## Three hundred

That target comes straight from [SCOPE.md](https://github.com/Gasta88/parkour_spotter/blob/1d1864c4b1c3c785c4a2b5e2ec7b429ccad4dff2/specs/SCOPE.md): about 300 labels to train XGBoost for Phase 2, compare it with the rule-based baseline and ship the winner. The database still contains exactly the fifteen seed rows from [seed-data.sql](https://github.com/Gasta88/parkour_spotter/blob/1d1864c4b1c3c785c4a2b5e2ec7b429ccad4dff2/scripts/seed-data.sql) and nothing else: ratings from zero to five, human scores from 0.02 to 0.95. Fifteen out of three hundred is 5%, leaving 285 labels — the target was twenty times the dataset I had. Spread over the 178 days between the last feature commit and the November audit, that is 1.6 labels a day. Less than two labels a day would have closed the gap during the six months I did not open the repo.

The size of the job looks less absurd once you count the candidates. In the default 2 km Padova window, `/analyze` returns 4,921 hexagons, but only 799 of them carry any feature at all. Three hundred labels would cover 38% of the feature-bearing cells; the fifteen seeds cover 1.9%. The target was not a fantasy; it was a bounded list in one city.

![The label gap and what 300 labels would cover]({{ '/assets/img/fig2-label-gap.svg' | relative_url }})

*Figure 2 — Fifteen seed labels, 285 missing, and the two daily rates that would have closed the gap. In the 2 km window, 300 labels is 38% of the 799 feature-bearing cells.*

The infrastructure for Phase 2 was already in the database: three tables, `model`, `model_evaluation` and `training_run`, thirty-one columns, all empty. The [init-db schema](https://github.com/Gasta88/parkour_spotter/blob/1d1864c4b1c3c785c4a2b5e2ec7b429ccad4dff2/scripts/init-db.sql) was ready in May; nothing ever wrote to it. There is no trainer script or trainer service, no `make train` target, no xgboost, scikit-learn or joblib in the dependencies, no model loading in the API and no comparison endpoint. [not-yet-implemented.md](https://github.com/Gasta88/parkour_spotter/blob/1d1864c4b1c3c785c4a2b5e2ec7b429ccad4dff2/specs/not-yet-implemented.md) lists five missing areas and eight open checkboxes, zero ticked. Even the calibration method that does exist asks for thirty samples, so the fifteen seed labels never reach its grid search; with fifteen it returns the defaults, `samples_used = 15` and MSE 0.0. Tool problem, not curve problem.

The annotator was the one piece built specifically to make labels cheap, and it is where the friction shows most clearly. It asks for twenty-one fields per label — eighteen numeric feature boxes, an H3 index, a rating and notes — and the H3 index has to be copied by hand out of a map popup. There is no "next unlabelled cell" queue, the annotator is a separate service on port 8001, and its auto-fetch call returns 404 because the `cell_feature` table it reads has zero rows and nothing ever writes to it. Worse, the six feature categories in the form (`walls`, `rails`, `gaps`, `stairs`, `vaults`, `open_spaces`) are not the twelve keys the scorer reads. Only `walls` matches exactly; `rails` and `stairs` are near misses for `rails_fences` and `steps`; the other eleven scorer keys never appear by name in the form. New annotator rows also save `human_score` as the 0–5 rating, while the seed rows and calibration live on a 0–1 scale — the detail from [the calibration post]({{ '/2027/01/calibrating-a-model-with-fifteen-labels/' | relative_url }}) that waits for the postmortem.

![Annotator form categories against scorer keys]({{ '/assets/img/fig4-annotator-friction.svg' | relative_url }})

*Figure 3 — The tool asked for gaps, vaults and open spaces; the scorer reads twelve keys. Only `walls` overlaps.*

**What dropped it was label fatigue.** Not the schema, not the model, not the map. The build was interesting; the 285 labels were not. Rating hexagons one at a time is boring evening work with no visible progress: there is no compiler error, no red test, no graph going up, just a number in a table that needs to get to three hundred while the interesting engineering sits behind it. When the fun part was done, the only path forward was a manual chore, and I stopped. The repo can show the *when* — 25 May, then 178 days of silence, then a November clean-up that added tests, CI, a lockfile, a licence and screenshots but no labels ([the testing post]({{ '/2027/01/mocking-postgis-is-lying-to-yourself/' | relative_url }})) — but it cannot show the *why*. This is the why. The plan page for this blog has a kill criterion precisely because side projects die quietly and a blog corpse is public and dated. This is the quieter corpse, now dated.

What I'd do differently is make the labels a by-product of using the tool. The map already knows which hexagons scored well; put a phone-friendly "rate this hexagon" button on the popup, next to the Street View link, and let every scouting trip leave a row behind. The dataset would grow from training sessions instead of discipline, and the annotator would not be a separate room you have to visit.

What is still broken is the same thing that was broken in May. The table still has fifteen labels, the thirty-one columns are still empty, and the learned scorer still does not exist. The fix is not a bigger model; it is a smaller chore.
