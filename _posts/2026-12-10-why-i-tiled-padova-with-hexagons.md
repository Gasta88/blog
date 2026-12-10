---
title: "Why I tiled Padova with hexagons"
date: 2026-12-10
project: "parkour_spotter"
type: "decision"
tags: ["geospatial", "h3", "postgis"]
---

I have strong opinions about walls. Not the political kind — the kind you can vault over. Parkour[^1] has been a constant since I was seventeen, and every time I moved it was one of the few anchors I kept: a way of staying rooted in the city I came from while learning a new one. The catch is that learning a new city on foot is slow. After a few years you can read a spot from the bus window — a wall at hip height, a rail that ends well, three steps that beg to be a precision jump — but you cannot scan a whole city that way, and once you have found your handful of good places it becomes very hard to spend your after-work hour on an exploration trip that might end with nothing.

Google Street View helped. Friends started combing satellite imagery for promising walls before ever leaving the house. It works, but it is a lot of staring at a screen when you could be outside jumping. So I did what every engineer does when a hobby gets inconvenient: I tried to turn it into a database query. The first problem turned out not to be parkour at all. It was an older question: how do you chop a city into pieces small enough to mean "this spot", but regular enough that a computer can compare them?

## A spot is not a point

A parkour spot is a few dozen metres of mixed features: a wall, some steps, a rail, a ledge, maybe a small building. To score it you need a unit of space roughly the size of a spot, and the same size everywhere, so that "twelve walls in this cell" means something in one neighbourhood and in the next.

I considered three units.

The obvious one is OpenStreetMap's own shapes — the points, lines and areas that volunteer mappers draw, and that osm2pgsql loads into `planet_osm_point`, `planet_osm_line` and `planet_osm_polygon`. It is tempting until you remember that OSM is a database and the map is only one rendering of it. Those geometries follow whatever a mapper decided to draw, they come in three incompatible types, and the things I care about — walls, rails, steps — are mostly lines, not neat little polygons. You cannot compare a wall to a staircase as "one unit of space".

The second option is squares: slippy-map tiles, MGRS, national grids, Eurostat's one-kilometre population grid, or geohash. Simple, ubiquitous, and wrong in a way that only shows up when you start looking at neighbours. In a square grid the diagonal neighbours are √2 farther away than the edge neighbours. Geohash is worse: a precision-8 cell in Padova is about 27 × 19 metres, a rectangle, and its width shrinks as you go north. Two cells that look equivalent are not equivalent.

![A square grid beside a hexagon grid: square neighbours sit at distance 1 and √2, while all six hexagon neighbours sit at distance 1.]({{ '/assets/img/fig1-neighbours.svg' | relative_url }})

*Figure 1 — squares make "look at the neighbours" mean two different distances; hexagons make it mean one.*

The third option is H3, [Uber's open-source grid](https://h3geo.org) that covers the globe in hexagons at sixteen resolutions, each cell carrying a 64-bit ID. Every neighbour is the same distance away, there is a hierarchy of resolutions, and there is a Postgres extension, `h3-pg`, so the bucketing can happen inside the database. (Honesty footnote: each resolution has exactly twelve pentagons. None of them are anywhere near Padova.)

![The same Padova block drawn with geohash-8 rectangles on the left and H3 resolution-11 hexagons on the right.]({{ '/assets/img/fig2-padova-grids.svg' | relative_url }})

*Figure 2 — the same patch of Padova, ~220 m across, in geohash-8 and in H3 resolution 11.*

Resolution 11 was an open question. About 25 metres of edge "felt right" for a spot. The H3 library puts the average edge at resolution 11 at about 28.7 metres, and neighbouring cell centres about 49–51 metres apart, so the 25-metre figure in my own README is a rounded-down guess — the sort of thing you only learn by checking. My code calls 50 metres the "diameter", which is the right number for the k-ring maths because it is really the centre-to-centre spacing. Definetly spot-sized, so I will take it.

## What the database actually does

The pipeline is less mysterious than it sounds. Python computes the k-ring of cells around the request and sends it to Postgres as a bigint array. For each of the [twelve feature queries](https://github.com/Gasta88/parkour_spotter/blob/1d1864c4b1c3c785c4a2b5e2ec7b429ccad4dff2/common/common/sql_queries.py) — walls, steps, rails, playgrounds and so on, spread across twenty-two `SELECT` blocks — Postgres maps every tag-matching feature's centroid to a cell with `h3_lat_lng_to_cell(ST_Transform(ST_Centroid(way), 4326)::point, 11)`, keeps the features that land in the k-ring, and groups by cell. The `ST_Transform` is not decoration: osm2pgsql stores geometry in Web Mercator (EPSG:3857) by default, and H3 wants latitude and longitude. Python never sees the individual walls, only per-cell counts, lengths and areas. That is the real win: the geometries never cross the wire, and the lower memory use follows from it. The neighbour smoothing then runs in Python on those per-cell scores.

There is one small annoyance worth a paragraph. `h3-pg` speaks bigint while Python's `h3` speaks hex strings, so there is a [converter in both directions](https://github.com/Gasta88/parkour_spotter/blob/1d1864c4b1c3c785c4a2b5e2ec7b429ccad4dff2/common/common/h3_utils.py). The asyncpg driver sometimes hands back a third shape — a string — which the converter passes through untouched. That is a story for another post.

Before I trusted any of this, I ran the gate I had written for myself: change the resolution to 10, then to 12, rerun the Padova analysis, and write down the prediction before looking. My prediction was tidy — fewer, bigger cells at 10, more, smaller ones at 12. The result was not. All three runs returned **4,921 cells**, because the k-ring depth is derived from a fixed 50-metre "diameter", not from the resolution. The scores did move — mean 0.284 at resolution 11, 0.310 at 10, 0.271 at 12 — but for a duller reason than I expected: bigger cells absorb more features each, while smaller cells cover far less ground. Same cell count, completely different footprint: roughly five kilometres of radius at resolution 10 and under one at 12. Resolution and coverage are two knobs, and the code currently ties one of them behind its back.

That leaves the alternative I skipped. Squares lost on neighbour distance, and it is worth being precise about why that matters, because it is not an aesthetic objection. The scorer smooths each cell with its ring of neighbours. In a square grid that smoothing is lopsided: the diagonal neighbours are farther away but get the same say as the edge neighbours, so a corner influence travels √2 farther than it should. Hexagons give all six neighbours the same distance, so the ring is honest. Geohash lost for a second reason: its rectangles change size with latitude, which means the same "cell" covers different ground in Padova and in Hamburg.

Hexagons have costs too, and I would rather name them. They do not nest perfectly across resolutions, so a coarse cell is not exactly a tidy bundle of finer ones. Nobody's mental map is hexagonal, which makes the output slightly alien to look at. And assigning each feature to one cell by its centroid is a compromise: the centroid of an L-shaped building, a courtyard block or a curved wall can fall outside the shape entirely, and a hundred-metre wall is counted in only one of the roughly three cells it crosses. `ST_PointOnSurface` fixes the first problem; splitting lines at cell boundaries would fix the second. Neither is free, and neither is done yet.

What hexagons did solve is *where*. They did not solve *what is in them*. OpenStreetMap does not have a tag for "nice wall to vault", which means the grid is only as good as the features I can squeeze out of volunteer mapping. That is the next problem. → F2.

[^1]: a.k.a. freerunning, or *l'Art du déplacement* — the [urban discipline](https://en.wikipedia.org/wiki/Parkour) of not paying for a gym membership.
