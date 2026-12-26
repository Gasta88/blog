---
title: "The alarm that went to the dead-letter queue"
date: 2027-04-21
project: "solar_pumps_iot_data_pipeline"
type: "concept"
tags: ["iot", "flink", "validation", "grafana", "fault-injection"]
---

Opinion first: a validator that looks at one message at a time can only catch the faults that exist inside one message. I knew that in the abstract. I did not know which of my breakages would slip through, so I broke my three fake solar pumps six different ways and counted where each one landed.

The pipeline is the last post's: a Python simulator publishing a reading every five seconds into RabbitMQ, a Flink job that parses and validates it, TimescaleDB underneath. [The validator](https://github.com/Gasta88/solar_pumps_iot_data_pipeline/blob/b3e88e1fcd42d175a2b432f5e64f3799e8477887/flink-jobs/telemetry-processor/src/main/java/com/solarpumps/flink/validation/TelemetryValidator.java) does two things: schema checks, are the required fields present, and range checks, is each number plausible on its own — irradiance under 1,500 W/m², vibration under 50 mm/s. A message that will not parse goes to one dead-letter queue, one that fails validation to another, and one that clears both into `raw_telemetry`, the table every operations dashboard reads.

I break things two ways. [The faults module](https://github.com/Gasta88/solar_pumps_iot_data_pipeline/blob/b3e88e1fcd42d175a2b432f5e64f3799e8477887/simulator/faults.py) mutates 5% of everything the simulator publishes, the ambient noise of the demo. [A helper script](https://github.com/Gasta88/solar_pumps_iot_data_pipeline/blob/b3e88e1fcd42d175a2b432f5e64f3799e8477887/scripts/simulate_failure.py) publishes one crafted message on demand. Six fault types, three of them reachable by both routes. Over 32 minutes of live running I collected 1,349 clean rows and 181 rejected ones.[^1]

![Six injected faults on the left, three destinations on the right, edges weighted by counted rows: high vibration and out of range go entirely to the validation DLQ, structural corruption splits 49 parse / 10 validation / 6 clean, missing field 21 / 4, and pump offline and stuck sensor go entirely into the clean table.]({{ '/assets/img/g3-destinations.svg' | relative_url }})

*Figure 1 — 25 messages of each fault, plus 40 extra corruption while hunting for the Null Island row and a 96-message stuck-sensor loop. The green edges on the bottom two faults are the problem.*

## Three faults worth going deep on

High vibration is the one I care about. A bearing on its way out reports 120 mm/s against a normal 0.5–4.0, sets `status: ALERT` and error code 9020. All 25 I sent landed in the validation DLQ with the same tidy complaint:

```text
error_timestamp          | pump_id  | error_type | error_reason
2026-12-26 08:29:14.98   | PUMP_001 | RANGE      | system.vibration_mm_s=120.0 out of range [0.0, 50.0]
2026-12-26 08:29:17.24   | PUMP_001 | RANGE      | system.vibration_mm_s=120.0 out of range [0.0, 50.0]
2026-12-26 08:29:19.49   | PUMP_001 | RANGE      | system.vibration_mm_s=120.0 out of range [0.0, 50.0]
```

Correct, and useless. The validator has ruled that a failing bearing is a bad sensor. The only message in my entire pipeline that says *this pump is dying* is filed under data quality.

What I did not predict is what that does to the dashboards. The Operations dashboard plots error codes from `raw_telemetry`. Codes 9010 and 9030 appear there, because those messages passed. 9020 never can: the row was diverted before it reached the table. That panel is not missing a filter — it is structurally incapable of showing the one fault the validator rejected.

Pump offline is worse, because it passes. Twenty-five messages, twenty-five clean rows. Every value is in range: rpm 0, flow 0, pressures 0, vibration 0, under 671 W/m² of sun that produces 0 W. Each number alone is fine and no rule relates them. The only thing that gives it away is a field the pump volunteers about itself — `status: FAULTED`, `error_code: 9010` — and nothing compares those to the rest of the message. The flow panels notice eventually, in the sense that a line at zero is easy to see, but that is arithmetic, not diagnosis.[^2]

Stuck sensor is where the draft of this post was simply wrong. A stuck sensor holds one value while everything around it moves, so my plan was to fire `stuck_sensor` repeatedly and photograph a flat line among noisy neighbours. There is no flat line. The helper script builds a fresh payload on every call and remembers nothing, so 25 consecutive sends produced 25 different irradiance values, spread 43 W/m² against a normal 56 W/m² — indistinguishable from good data.

The fault's real signature is one assignment: panel power set equal to irradiance. A real panel turns about 41% of light into power; this one claims 100%. That is the entire trace, and the validator waves it through because the power ceiling is 3,000 W and 700 W is comfortably under it.

![Panel efficiency per pump per minute: all three sit in a tight band at 0.41, Nairobi dips toward 0.2 during the pump-offline batch, Kisumu steps to 0.69 for the announced stuck-sensor loop and Mombasa steps to the same 0.68 for the silent variant.]({{ '/assets/img/g3-stuck-power.svg' | relative_url }})

*Figure 2 — The two spikes are the same fault. The only difference is that one of them announces itself.*

So I built the fault the way it would happen on a real pump: a frozen sensor, the same value every five seconds, `error_code: 0`, `status: OPERATIONAL`. Twelve rows at 751.9 W/m², identical to the decimal point. The validator saw twelve flawless messages and no panel flagged them. The announced version surfaces only because my script stamps `DEGRADED` on it — the dashboard is catching my labelling, not the stuckness.[^3]

## The faults I had dismissed

I wrote predictions for all six from the source before running anything. The three above came true exactly as predicted, and so did the fourth: out of range, 25 sent, 25 rejected. The surprise was in the two I had planned to cover in a sentence each, on the assumption that they behave. Both leak.

Missing field drops one of four sections at random. Three are required and the validator says so. The fourth is `environment`, which it skips entirely (`if (msg.getEnvironment() != null)`), so a message with no environment block is valid. Then [the sink](https://github.com/Gasta88/solar_pumps_iot_data_pipeline/blob/b3e88e1fcd42d175a2b432f5e64f3799e8477887/flink-jobs/telemetry-processor/src/main/java/com/solarpumps/flink/sink/TimescaleDbSinkFactory.java) has to write a row, finds no environment, and writes 0.0 and 0.0. Four of my 25 messages became clean rows asserting 0 °C and 0% humidity in Kenya. Missing data did not become a hole; it became a plausible reading.

Structural corruption splits three ways. Most of it — 49 of 65 messages — is unparseable and reaches the parse DLQ as designed. Ten became `SCHEMA` failures in the *validation* DLQ: `pump: null` parses happily, then fails a presence check. Six were accepted, because [the location class](https://github.com/Gasta88/solar_pumps_iot_data_pipeline/blob/b3e88e1fcd42d175a2b432f5e64f3799e8477887/flink-jobs/telemetry-processor/src/main/java/com/solarpumps/flink/model/LocationTelemetry.java) declares latitude and longitude as primitive doubles and ignores unknown properties, so `{"lat": "NaN", "lon": null}` deserialises into a valid object at 0.0, 0.0 with a null region. Six Nairobi pumps relocated to the Gulf of Guinea.[^4]

![A longitude-latitude plane from 12°W to 44°E: the three Kenyan sites cluster at the right edge, and eight rows sit at latitude zero, longitude zero, off the coast of Ghana.]({{ '/assets/img/g3-null-island.svg' | relative_url }})

*Figure 3 — Eight rows, six of them mine, at the one coordinate that means "we did not know".*

Where this ends up is the dashboards, and each one sees the wrong half. [Data Quality](https://github.com/Gasta88/solar_pumps_iot_data_pipeline/tree/b3e88e1fcd42d175a2b432f5e64f3799e8477887/config/grafana/dashboards) reads `dlq_records`: error types, a per-minute rate, the last ten rejected payloads. That is where my vibration alarm now lives, filed as a data-quality incident. Operations reads `raw_telemetry`, so it inherits the leaks — an underperforming table that sorts a zero-flow pump to the top, and a geomap that takes each pump's latest row, so a corrupted reading drops the dot in the Atlantic until the next message lands.[^5] All six faults appear somewhere between the two, usually in the wrong dashboard wearing the wrong label.

Checking that surfaced two more of the same disease. The Data Freshness panel shows `last_status` as `MAX(status)`, and on text that is alphabetical: a pump most recently `FAULTED` reports `OPERATIONAL`, because O follows F. The underperforming table's `last_error_code` is a `MAX` too, not a latest. Both are a per-row aggregate posing as a time-aware one, which is exactly what the validator does to my alarms.

What is still broken is the part that would fix any of this. The Flink job's 1-minute and 5-minute windows compute averages and counts and nothing else, so nothing compares a pump to its own recent history; a frozen sensor stays invisible by design. There is no cross-field check either, and one ratio — power over irradiance — would have caught the stuck sensor on a single message with no history at all. And the most alarming reading my pipeline ever produced is sitting in a dead-letter queue with no consumer and no retention policy. Next I build the windowed check I could not write per message, which would finally make those aggregation windows earn their keep.

[^1]: Attribution, because the ambient 5% stream runs the whole time. The three crafted faults are exact: error codes 9010, 9020 and 9030 are written only by the helper script, so counting rows by code counts sends. The three shared faults are counted inside each send window on `PUMP_001` (the script only ever spoofs that pump) minus the ambient contribution measured on the other two pumps. As a cross-check, Flink's own Prometheus counters matched the table exactly at a mid-run snapshot: 65 range errors, 40 schema errors, both ways.

[^2]: The handler zeroes motor voltage as well, which I had predicted wrong: I expected 48 V and 0 A, an open circuit, and got 0 V and 0 A. Both are in range, so the correction changes the colour of the story and not its shape. Normal vibration in the generator is uniform between 0.5 and 4.0 mm/s, so the 50 mm/s ceiling never bites good data — that bound exists only to fail injected faults.

[^3]: Even a truly frozen irradiance would be hard to see in the raw signal. The steepest slope of the simulator's sun is 4.8 W/m² per minute, so over a five-minute stretch a stuck value drifts only 24 W/m² from where the noise puts the neighbours — half a standard deviation.

[^4]: The odds per scripted send are 1/12: a quarter chance the corruptor picks `location`, a third that it picks the object variant. The ambient stream reaches it at 0.05 × 1/3 × 1/4 × 1/3, one row every 720 messages, about 20 minutes of simulation. I observed six in 65 scripted sends, 9.2% against a predicted 8.3%, plus two more from the ambient stream.

[^5]: I checked the geomap query against the run and it behaved as advertised in the unhelpful direction: `DISTINCT ON (pump_id) … ORDER BY time DESC` returned the normal Nairobi coordinates, because the latest row had arrived clean. Eight rows in the Atlantic, and the map never blinked. A fault that persists for one reading is a fault no dashboard at 5-minute resolution can show.
