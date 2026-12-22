---
title: "Mocking PostGIS is lying to yourself"
date: 2027-01-27
project: "parkour_spotter"
type: "decision"
tags: ["testing", "testcontainers", "postgis", "ci"]
---

The nicest test suite I ever wrote for this project would have passed while the app couldn't even start. This is not a made-up story. Six months after I stopped working on it, a portfolio clean-up found that the services were missing a small dependency they need to start up. The tests had been green the whole time.

Actually, "green" is doing some heavy lifting there. They were green because the database tests were skipping themselves. The old test setup checked for Docker on a network port that Docker Desktop does not open, decided there was no Docker, and quietly skipped everything that touched the database. What was left was a pile of unit tests with a fake database, nodding along.

## The fake database agrees with you

The important part of this project is the database query. Turning map shapes into the right hexagons, measuring lengths, keeping track of units: the bugs live in the SQL, not in the Python around it. A fake database returns whatever rows you told it to return. It cannot tell you that your query asked for metres where the database expected degrees, because it never runs your query at all. That is exactly the problem from [the post where the projection broke]({{ '/2026/12/it-never-worked-in-padova/' | relative_url }}): I could not be trusted to know whether the coordinates were right, and neither could a made-up result I typed into a test by hand.

So I set myself a test. Break the coordinates the same way they were broken before, and predict which test notices and what it says. I tried four ways of breaking it against the new tests, which use a real database in a container.

Drop the coordinate conversion from all twelve queries, and nothing throws an error. The numbers simply land in the wrong hexagons, every query returns zero results, and the suite reports `3 failed, 125 passed`. The three failures are the end-to-end request (`assert 0 > 0`), the wall test (`assert 0 >= 1`) and the playground test (`assert 0 > 0`).

Drop a different coordinate conversion — the one used when measuring distance on the curved Earth — and the database is less polite: `ERROR: Only lon/lat coordinate systems are supported in geography.` My code catches that error, skips the feature and carries on. So the test never sees the database message; it only sees the same three failures about zero features. Meanwhile, the five tests with a fake database pass every time.

![Four ways of breaking the coordinate conversion and which tests notice]({{ '/assets/img/fig1-mutation-matrix.svg' | relative_url }})

*Figure 1 — I broke the coordinates four different ways. The fake-database tests stayed green even when the SQL returned nothing; the real-database tests failed on empty results, not on the database error.*

If only the wall query loses its coordinate conversion, just one test fails: the one that inserts a wall and checks that it comes back. The bigger end-to-end tests still pass because the test data also includes stairs, a fence and a bench, and "some hexagons have some features" is a low bar that the other types clear. Break only the wall *length* conversion and all three tests fail — but only by accident. All the queries share one database connection, so the first hidden error leaves that connection broken, and the next eight queries fail too. My error handling was not just hiding one bad query; it was letting one failure quietly take out the rest.

![A fake database returning canned rows beside a real database refusing the same broken query]({{ '/assets/img/fig2-mock-vs-real.svg' | relative_url }})

*Figure 2 — The fake database returns the rows you invented. The real one runs the broken query, refuses it, my code swallows the refusal, and the score falls back to the default for an empty hexagon: 0.268941.*

That number is the one from Hamburg. No features means a score of zero, which the final formula turns into 0.268941. The test that should be shouting sees a perfectly valid list of hexagons, each with a polite beige score.

## What replaced it

A real database in a container. [`testcontainers` starts a PostGIS database with map extensions](https://github.com/Gasta88/parkour_spotter/blob/25b1562c97648b30ca2a4236c9f8dcf771e2164a/conftest.py) once per test session, waits for the database setup to finish, and gives every test fresh tables. The setup step used to flake because the database image restarts itself partway through setup; now the tests wait for the final "ready" message. When tests finish, the container is thrown away.

The [test data is small and fixed](https://github.com/Gasta88/parkour_spotter/blob/1d1864c4b1c3c785c4a2b5e2ec7b429ccad4dff2/scripts/test-fixtures/sample_osm_features.sql): six map items — a wall, some stairs, a fence, a bench, a fitness station and a parking area. Tests now check what the database actually returns. The test setup also looks for Docker where Mac users actually have it (Colima or Docker Desktop), because the default location is wrong on macOS.

It is not a complete net yet. Some queries expect columns that exist in the real map database but were never added to the simplified test tables. The parking query asks for a tags column that is not there, and a few other queries fail for similar reasons. Because all queries share one connection, the first error breaks the rest, so only four of the twelve queries get a fair run. The test data includes a bench, a fitness station and a parking area that the code never sees. The suite is honest about the bug I broke on purpose; it is not yet honest about everything else.

The other half of the clean-up was [continuous integration](https://github.com/Gasta88/parkour_spotter/blob/1d1864c4b1c3c785c4a2b5e2ec7b429ccad4dff2/.github/workflows/ci.yml): on every push, GitHub checks code style and runs the tests from a fresh install using a locked list of dependency versions. That locked list had been ignored by git until mid-November. The same clean-up added the missing dependency, gave the database address a default so a fresh copy without a settings file no longer crashes with `database_url Field required`, fixed the Docker ignore rules, and added the wait for the database to be ready.

Why did it run in May, then? Two reasons, mostly. The database tests were skipping themselves because of that wrong port check, so nothing ever opened a real connection. And on this kind of computer, the database library installs a helper package anyway, by accident; the locked list shows it doing so. The missing dependency only bites on a machine where that accident does not happen, and then the first database call fails with `ValueError: the greenlet library is required to use this function.` So adding it was not a heroic fix; it was writing down a dependency that used to arrive by luck. The database address, on the other hand, fails immediately on a fresh copy, green tests or not.

The alternative I rejected was keeping the fake database. It lost because it cannot test the one thing that keeps breaking: the database query itself. The real database costs speed and a dependency: 27 of the 128 tests need Docker, the whole suite takes about 17 seconds instead of under one, and startup adds a few seconds every run.

![Runtime of the fake-database tests, the pure-Python tests, and the full suite]({{ '/assets/img/fig5-cost-of-honesty.svg' | relative_url }})

*Figure 3 — Sub-second for pure-Python and old fake-database tests, seconds once the real database is involved. The gap is the price of actually running the query.*

Fake databases still make sense for plain Python I can check by hand — the hexagon maths, the scoring arithmetic, the parameter search. Those 101 tests stay fast and stay fake. What the real database bought me is a suite that would actually fail if the coordinates broke again, and that tells me which check lost faith instead of passing quietly. It cannot tell me the test data is still only half-checked: twelve queries, four types really tested, eight quietly broken. That is the next thing to fix.
