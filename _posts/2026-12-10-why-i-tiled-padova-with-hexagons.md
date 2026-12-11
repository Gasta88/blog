---
title: "Why I tiled Padova with hexagons"
date: 2026-12-10
project: "parkour_spotter"
type: "decision"
tags: ["geospatial", "h3", "postgis"]
---

I have strong opinions about walls, mostly the kind you can vault over. Parkour[^1] has been a constant since I was seventeen, and every time I moved it was one of the few anchors I kept: a way of staying rooted in the city I came from while learning a new one. 
The catch is that learning a new city on foot is slow. After a few years you can find a spot from the bus window (a wall at hip height, a rail that ends well, three steps that beg to be a precision jump) but you cannot scan a whole city that way, and once you have found your handful of good places it becomes very hard to spend your after-work hours on an exploration trip that might end with nothing.

Google Street View helped. Friends started combing satellite imagery and creating personal Google Maps to share. It works, but it is a lot of staring at a screen when you could be outside jumping. Wearing my engineering hat, I tried to turn my favourite hobby into a database query. Immediately the problem became self-evident: how do you chop a city into pieces small enough to mean "this is a training spot", but regular enough that a computer can compare them?

## A spot is not a point

![One of the many places to train in Padova]({{ '/assets/img/fig1-cittadella-padova.png' | relative_url }})

*Figure 1 — Padova, Italy.*

A [parkour spot](https://parkour.spot/fr/evry/3H2Cxey0XZbr6XSljO54) is a few dozen metres of mixed features: a wall, some steps, a rail, a ledge, maybe a small building. To score it you need a unit of space roughly the size of a spot, and the same size everywhere, so that "twelve walls in this cell" means the same thing in one neighbourhood as in the next.

I considered three units.

The obvious one is OpenStreetMap (OSM)'s own shapes, like the points, lines and areas that volunteer mappers draw, and that [osm2pgsql](https://osm2pgsql.org) loads into dedicated tables (`planet_osm_point`, `planet_osm_line` and `planet_osm_polygon`).
Sounds cool but then you remember that OSM is a database and the map is only one rendering of it. Those geometries are sprinkled with mapper biases, come in three incompatible types, and the features I care about are mostly lines, not neat little polygons. Comparing entities becomes a nightmare.

The second option is squares: [slippy-map tiles](https://wiki.openstreetmap.org/wiki/Slippy_map_tilenames), MGRS, national grids, Eurostat's one-kilometre population grid, or [geohash](https://en.wikipedia.org/wiki/Geohash). They are simple but wrong when you start looking at neighbours.
In a square grid the diagonal neighbours are √2 times farther away than the edge neighbours. In a precision-8 cell in Padova a geohash is about 27 × 19 metres, a rectangle, and its width shrinks as you go north. Another type of comparison nightmare.

![A square grid beside a hexagon grid: square neighbours sit at distance 1 and √2, while all six hexagon neighbours sit at distance 1.]({{ '/assets/img/fig2-neighbours.svg' | relative_url }})

*Figure 2 — squares make "look at the neighbours" mean two different distances; hexagons make it mean one.*

The third option is H3, [Uber's open-source grid](https://h3geo.org) that covers the globe in hexagons at sixteen resolutions, each cell carrying a 64-bit ID. Every neighbour is the same distance away, resolutions form a hierarchy, and a Postgres extension, `h3-pg`, lets the bucketing happen inside the database. (Honesty footnote: each resolution has exactly twelve pentagons and none of them are anywhere near Padova.)

![The same Padova block drawn with geohash-8 rectangles on the left and H3 resolution 11 hexagons on the right.]({{ '/assets/img/fig3-padova-grids.svg' | relative_url }})

*Figure 3 — the same patch of Padova, ~220 m across, in geohash-8 and in H3 resolution 11.*

Resolution 11 was an open question for these polygons. An edge of about 25 metres "felt right" for a training spot. This yields an average edge of about 28.7 metres, and neighbouring cell centres about 49–51 metres apart. The 25-metre figure is a rounded-down guess. Definitely spot-sized, so I will take it.

## What the database actually does

The pipeline is simple. Python computes the k-ring[^2] of cells around the request and sends it to Postgres as a bigint array. For each of the [twelve feature queries](https://github.com/Gasta88/parkour_spotter/blob/1d1864c4b1c3c785c4a2b5e2ec7b429ccad4dff2/common/common/sql_queries.py), Postgres maps every tag-matching feature's centroid to a cell with:

```
 h3_lat_lng_to_cell(ST_Transform(ST_Centroid(way), 4326)::point, 11)
``` 

It keeps the features that land in the k-ring, and groups by cell.

The `ST_Transform` function converts [Web Mercator](https://en.wikipedia.org/wiki/Web_Mercator_projection) (how osm2pgsql stores geometry by default) into latitude and longitude (what H3 needs). 
Python sees only per-cell counts, lengths and areas. That is the real win: the geometries never cross the wire, and the lower memory use follows from it. 
The neighbour smoothing then runs in Python on those per-cell scores.

Just a tiny little problem: Postgres' `h3-pg` speaks `bigint` while Python's `h3` speaks hex strings, so there is a [converter in both directions](https://github.com/Gasta88/parkour_spotter/blob/1d1864c4b1c3c785c4a2b5e2ec7b429ccad4dff2/common/common/h3_utils.py). The asyncpg driver sometimes hands back a third shape as a string, which the converter passes through untouched. That is a story for another post.

## When the plan meets reality

Before I trusted any of this, I had to verify my assumptions: change the resolution to 10, then to 12, rerun the Padova analysis, and write down my prediction before looking. 

My prediction was fewer and bigger cells at resolution 10, against more and smaller ones at resolution 12.
Reality had something to say about it: all three runs returned **4,921 cells**. 

The k-ring depth is derived from a fixed 50-metre "diameter", not from the resolution. The scores did move (mean 0.310 at resolution 10 → 0.284 at 11 → 0.271 at 12) because bigger cells absorb more features each, while smaller cells cover far less ground. 
Same cell count, completely different footprint: roughly five kilometres of radius at resolution 10 and under one kilometre at resolution 12.

To reiterate:
- Squares lost on neighbour distance. 
- Hexagons give all six neighbours the same distance. 
- Geohash rectangles change size with latitude, which means the same "cell" covers different ground in Padova and in Hamburg (more on this option in future posts).

But hexagons have costs too: 
- They do not nest perfectly across resolutions, so a coarse cell is not exactly a tidy bundle of finer ones. 
- Nobody's mental map is hexagonal, which makes the output slightly alien to look at. 
- Assigning each feature to one cell by its centroid is a compromise: the centroid of an L-shaped building, a courtyard block or a curved wall can fall outside the shape entirely, and a hundred-metre wall is counted in only one of the roughly three cells it crosses. 

The `ST_PointOnSurface` function fixes the first problem; splitting lines at cell boundaries would fix the second. Neither is free, and neither is done yet.

## Final thoughts

What hexagons did solve is *where*. They did not solve *what is in them*. OpenStreetMap does not have a tag for "nice wall to vault", which means the grid is only as good as the features I can squeeze out of volunteer mapping.

That is the next problem.

[^1]: a.k.a. freerunning, or *l'Art du déplacement* — the [urban discipline](https://en.wikipedia.org/wiki/Parkour) of not paying for a gym membership.

[^2]: the set of all H3 cells reachable from a centre cell within *k* grid steps.