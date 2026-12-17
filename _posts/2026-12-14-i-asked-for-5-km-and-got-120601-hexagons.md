---
title: "I asked for 5 km and got 120,601 hexagons"
date: 2026-12-14
project: "parkour_spotter"
type: "incident"
tags: ["h3", "performance", "geospatial"]
---

A frozen browser tab is the most honest code review you will ever get. It does not argue, it does not leave a polite comment on the pull request, it just stops, and the laptop fan takes over the conversation. That is how I discovered that my parkour-spotting map had been quietly answering a much larger question than the one I had asked.

In the last post, I asked the tool for 5 km and it handed back 10. One evening I pointed it at Padova, asked for a five-kilometre circle, and hit *Analyse*. The request came back, the tab tried to draw the answer, the map froze, and the laptop began to sound like a small aircraft. The server had done its part in about four seconds; the browser was the thing that died. Nothing crashed on the other side of the wire; it just kept sending. It was choking on a 16 MB GeoJSON file, most of it the same short record repeated a hundred and twenty thousand times: **120,601 hexagons**. This is for a city I can cross on a bike before lunch.

A five-kilometre radius is a ten-kilometre-wide patch of city. What reached the browser was a twenty-kilometre-wide patch of hexagons, each wrapped in its own little JSON object. I did not need a bigger map; I needed the map I had asked for.

## An edge is not a step

The tool is simple: you give it a point and a radius; it returns scored hexagons, one score per cell, coloured on a map. Under the hood the radius becomes a *ring depth*, `k`, and then H3 is asked for every cell within `k` steps of the centre (a `grid_disk`). Think of it as walking outward from a cell, not measuring the distance along a fence. The number of cells in a filled k-ring is `3k(k+1)+1`, which is quadratic: double `k` and you do not get twice the hexagons, you get roughly four times as many. A small mistake here grows fast.

![How many hexagons a radius buys, before and after the fix. Both curves are 3k(k+1)+1; the only difference between them is what the radius is divided by.]({{ '/assets/img/fig1-cells-vs-radius.svg' | relative_url }})

*Figure 1 — the same quadratic, two divisors: dividing by the edge (red) and by the centre-to-centre step (blue).*

The bug was a units mistake dressed up as arithmetic. The [k-ring helper](https://github.com/Gasta88/parkour_spotter/blob/25b1562c97648b30ca2a4236c9f8dcf771e2164a/common/common/h3_utils.py) turned kilometres into a ring depth by dividing by 25 metres (the approximate *edge length* of a resolution-11 cell). But `k` does not count edges. One step outward moves you from one cell's centre to the next, and at resolution 11 that distance is about 49–51 metres: roughly 1.7 times the edge. Every step was covering almost twice the ground I thought it was, so a five-kilometre request became `k = 200` rings instead of roughly a hundred. Because the cost is quadratic, the second hundred rings were the expensive ones.

![Two adjacent hexagons: the shared edge is about 29 metres, while the centre-to-centre step is about 50 metres.]({{ '/assets/img/fig2-edge-vs-step.svg' | relative_url }})

*Figure 2 — one step is √3 × the edge, about 50 m, not 29 m. Dividing by the edge doubled the ring depth.*

I checked this by running the real H3 library against the old and new constants in Padova. Before: 5 km became `k = 200`, **120,601 cells**, with the outermost ring sitting between 8.5 and 10.2 km from the centre. After the fix, dividing by 50 metres instead, the new 2 km default gives `k = 40` and **4,921 cells**, reaching 1.7–2.0 km in 736 KB (143 KB gzipped) and taking a second and a half. The same 5 km request now lands at `k = 100` and 30,301 cells. Same city, same map, ninety thousand hexagons it did not need to think about.

## What I got wrong

I confused an edge with a step. But the real issue is subtler: the bug made the answer *bigger without making it look wrong*. More hexagons, each a perfectly reasonable-looking cell, is exactly what a working heatmap is supposed to look like. The map looked busy and detailed, which is what a good map looks like. It was busy because it covered twice the ground, not because it knew more. The failure was performance, not an absurd-looking output. A single test asserting the distance from the centre to the outer ring would have caught it in one line, but I had not written it.

The solution was four fixes bundled into [one commit](https://github.com/Gasta88/parkour_spotter/commit/90632f099cb6611af876f9352cc7dede81521424) written at 22:17: the ring maths corrected; zero-score cells dropped on [the server](https://github.com/Gasta88/parkour_spotter/blob/25b1562c97648b30ca2a4236c9f8dcf771e2164a/services/api/app/services/scorer_pipeline.py)[^1]; gzip turned on in nginx; and a score slider added on the client. The default radius also quietly fell from 5 km to 2 km.

The API still accepts a 10 km radius, and with the corrected maths that is `k = 200` again and the same 120,601 hexagons. They now carry real features instead of a flat baseline, so it is 16.7 MB and about nine seconds. And because the k-ring is a hexagon, not a circle, coverage falls roughly 15% short along its flat sides: the outer ring reaches only 0.85–1.02 times the radius you asked for. Neither is fixed. The next time I ask for 5 km, I would like to get something close to 5 km, and I would like the tab to survive it. And when it does, the scores inside those cells still need to mean something.

[^1]: The scorer is a sigmoid, so a cell's score is essentially never exactly zero. This "fix" removes almost nothing. It shipped anyway, because the payload line in the commit message looked better with it in.
