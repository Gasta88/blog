---
title: "It never worked in Padova. Then I tried Hamburg"
date: 2026-12-12
project: "parkour_spotter"
type: "incident"
tags: ["geospatial", "postgis", "osm", "debugging"]
---

The [last post]({{ '/2026/12/why-i-tiled-padova-with-hexagons/' | relative_url }}) ended by saying the grid is only as good as the tags on the map. Since I did my first experiment on Padova, I had to admit that results were not very good. Testing a geospatial tool only on your home town is like testing a recipe only on your mum: everything looks great, nobody complains, and you learn nothing. I have been living and doing parkour in other cities, so I thought I'd give Hamburg (Germany) a chance. I spent ~3 years there and I still remember a couple of places where I used to meet other practitioners to spend afternoons and weekends.
During the new analysis three separate things turned out to be wrong, and none of them were really about Germany.

## The map was a single flat colour

Before trusting the fix, I ran the pre-fix code against Padova again.
The extract had loaded the necessary data (60,866 points, 64,563 lines and 140,466 polygons). A 0.5 km request came back with 331 cells; every single one scored 0.268941. On the other hand, a 2 km request was returning 4,921 cells, and every one of those scored 0.268941 too.

The same number, to six decimals, everywhere. No bueno.

![Before and after the fix over the same 0.5 km Padova window]({{ '/assets/img/fig1-padova-flat-vs-fixed.svg' | relative_url }})

*Figure 1 — The same 0.5 km window over Padova, before and after the fix. On the left, all 331 cells carry the empty-feature baseline, 0.269. On the right, 63 of them finally carry real OSM features.*

It turned out that all my cells were empty and the scorer was yielding this baseline. With no features, the weighted sum is zero, and the sigmoid lands on 0.268941.[^1] My heatmap was a wall painted one shade of beige, with a legend attached to it. It was supposed to have different gradient colours, but I naively settled for a single Pantone sample thinking it was working.

After a bit of digging, the root cause was a choice I made and forgot about. A map projection is a decision: you take a curved planet and flatten it, and every library downstream assumes it knows which flattening you picked. Mine was storing the map in metres — Web Mercator, the default — while the tools downstream wanted degrees. H3 and Postgres' `geography` type both speak longitude and latitude.

So the pre-fix queries were handing metres to functions that expected degrees, and the database said so, politely, twice. Here is one of the two complaints:

```
ERROR: Only lon/lat coordinate systems are supported in geography.
```

Both were the database telling me I had passed the wrong units. But my feature extractor caught the errors and moved on. Every query failed, every cell got an empty feature dictionary, and every cell got the baseline score. The bug was not hiding. It was being caught, logged nowhere, and thanked for its service.

![Web Mercator metres handed to functions that expect degrees]({{ '/assets/img/fig2-projection-bug.svg' | relative_url }})

*Figure 2 — The pre-fix query gave Web Mercator metres to functions that wanted degrees. Both refused; the extractor swallowed both refusals.*

## Three bugs, one branch

The first bug is the projection, fixed with a coordinate transform in every query: metres become degrees before H3 or `geography` sees them.[^2]

The second is a calibration that was never calibrated. In the same fix I raised the area weights roughly fifteen-fold:

- playgrounds from 0.02 → 0.3
- parking from 0.015 → 0.2

Those weights act on polygon area — how many square metres of playground or parking lot a cell contains. So I checked how much there actually was. In that 0.5 km window, only 2 of the 63 cells with any features had any polygon area at all. Re-scoring every cell with the old weights and then the new ones gave almost the same ranking, and the match with my hand-written human scores barely moved (0.947 to 0.935). The 15× bump was a guess made once areas finally existed, not a calibration at all.

The third bug is the small one I promised last time. The database and Python disagreed about what a cell ID looks like — one called it a number, the other a hex string. The converter now accepts all of them for the price of an afternoon and one `isinstance` check.

![Human score against model score for the fifteen seed spots]({{ '/assets/img/fig3-seed-scores.svg' | relative_url }})

*Figure 3 — The fifteen seed spots, human score against what `/analyze` returns. The best human spot (0.95) lands at 0.37; the worst (0.02) lands at 0.65.*

## What I got wrong

The projection was the bug. The mistake was bigger: my only acceptance test was that the map had colours on it. A heatmap is the most convincing-looking wrong answer there is. If it has a legend and it has a gradient, it is probably a chart, right? Scoring a known spot and comparing it to what I expected would have caught it sooner.

Some acceptance data already existed in the form of fifteen seed annotations placed on `main` before the pre-fix commit went in — [PR #6](https://github.com/Gasta88/parkour_spotter/pull/6). All of them were hand-written human scores from 0.02 to 0.95, and I never ran them.

Then I ran it on what the code actually pulls from OpenStreetMap, not the tidy hand-written features. After the fix, `/analyze` still disagrees with the humans: essentially zero correlation (Pearson −0.22, Spearman 0.01). The spot I rated 0.95 comes back at 0.37. The spot I rated 0.02 (an open grass field with nothing in it[^3]) comes back at 0.65. The colours are no longer flat, and they are still not right. This shows that a map can be confidently, quantifiably wrong, and now I have a number that says so.

## Final thoughts

What the fix bought me is trust in *where* the tool looks, not in *what* it sees. The grid now finds features, and the weights still do not agree with a human about which features make a good spot. That was always the next problem, and it is still the next problem.

Separately, there is an older bug I have been living with for months: I ask for 5 km and get 10. That one is next.

[^1]: With no features the raw score is zero; plug that into the sigmoid, 1 / (1 + e^(−(0 − 2) × 0.5)), and 0.268941 is what falls out.
[^2]: The loader is `osm2pgsql`, which stores geometry in Web Mercator (EPSG:3857), in metres, unless you pass `--latlong` — and [the entrypoint](https://github.com/Gasta88/parkour_spotter/blob/1d1864c4b1c3c785c4a2b5e2ec7b429ccad4dff2/scripts/osm-loader/entrypoint.sh) never did. The fix itself is `ST_Transform(..., 4326)` in each query, which converts metres to degrees before H3 or `geography` ever see them.
[^3]: still good for parkour activities and conditioning, but not the most exciting option
