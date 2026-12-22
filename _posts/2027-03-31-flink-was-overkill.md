---
title: "Flink was overkill. I used it anyway"
date: 2027-03-31
project: "solar_pumps_iot_data_pipeline"
type: "decision"
tags: ["iot", "flink", "rabbitmq", "timescaledb", "streaming"]
---

Three fake pumps sending a reading every five seconds is 0.6 messages a second. A cron job and a Postgres table would have coped, but I decided to wire RabbitMQ to Apache Flink to TimescaleDB anyway, because I wanted to learn Flink (and because nine containers in a Docker Compose file look more like a data platform than one cron line). This is what that choice bought and what it did not.

The path is in [the architecture doc](https://github.com/Gasta88/solar_pumps_iot_data_pipeline/blob/b3e88e1fcd42d175a2b432f5e64f3799e8477887/docs/architecture.md): a Python simulator publishes JSON every five seconds to the `iot.data` topic exchange, which binds to the durable `telemetry.raw` queue. [The Flink job](https://github.com/Gasta88/solar_pumps_iot_data_pipeline/blob/b3e88e1fcd42d175a2b432f5e64f3799e8477887/flink-jobs/telemetry-processor/src/main/java/com/solarpumps/flink/TelemetryPipelineJob.java) reads that queue, parses each message, assigns event-time timestamps and watermarks, validates the reading, and sends valid rows three ways: into `raw_telemetry`, onto a second RabbitMQ queue called `valid.telemetry`, and through one-minute and five-minute windows into `aggregated_metrics`. Parse failures and validation failures take the dead-letter side outputs to `dlq_records` and `dlq.invalid`. Prometheus scrapes the containers and Grafana draws the dashboards.

![Pipeline from simulator through RabbitMQ to a Flink job, with valid rows branching to three destinations and both dead-letter paths merging into two sinks.]({{ '/assets/img/g2-pipeline.svg' | relative_url }})

*Figure 1 — Both dead-letter side-outputs, parse errors and validation errors, share a pair of sinks in TimescaleDB and RabbitMQ.*

## What the boxes bought

RabbitMQ buys boring isolation. The simulator and the Flink job can fail independently, which I demonstrated by accident when I stopped the TaskManager: the simulator kept publishing into `telemetry.raw` while no consumer was running, and RabbitMQ held the readings until the TaskManager came back about half a minute later. At 0.6 messages a second the buffer never grew past a few dozen messages, but the separation exists.

Flink is where the streaming flavour of the project shows up. The job uses event-time watermarks with 10 seconds of bounded out-of-orderness, tumbling windows of 1 and 5 minutes keyed by pump, and checkpoints every 60 seconds ([the job](https://github.com/Gasta88/solar_pumps_iot_data_pipeline/blob/b3e88e1fcd42d175a2b432f5e64f3799e8477887/flink-jobs/telemetry-processor/src/main/java/com/solarpumps/flink/TelemetryPipelineJob.java)). In the live run a one-minute window held 12 readings per pump and a five-minute window held 60, which is exactly what three pumps on a five-second cadence should produce. The job graph in the Flink UI is less impressive than the pitch: operator chaining collapsed most of the pipeline into a single box.

![Flink job graph with five vertices: one combined source-to-valid-sinks box, two DLQ sinks, and one-minute and five-minute aggregation vertices.]({{ '/assets/img/g2-flink-job-graph.png' | relative_url }})

*Figure 2 — Flink chained parser, watermarks, validator and both valid sinks into one vertex; only the DLQ sinks and the window aggregations got their own boxes.*

The 10-second watermark is what lets a reading arrive late and still count, and it also means a window stays open about 10 seconds past its boundary. At 0.6 messages a second that is six readings of patience.

![Timeline of event time with a reading at 37 seconds, the newest event at 45 seconds, and the watermark at 35 seconds.]({{ '/assets/img/g2-timeline.svg' | relative_url }})

*Figure 3 — A reading stamped 37 s arrives late while the newest event is 45 s; the 10 s watermark at 35 s keeps the [30, 40) window open long enough to include it.*

The RabbitMQ source constructor takes `usesCorrelationId`; I passed `true` with a comment saying "use correlation IDs for exactly-once". The [simulator's publisher](https://github.com/Gasta88/solar_pumps_iot_data_pipeline/blob/b3e88e1fcd42d175a2b432f5e64f3799e8477887/simulator/publisher.py) never sets one, so I flipped the flag to `false` and changed the comment to "simulator does not set correlation IDs". A delivery guarantee is a contract with the producer, not a flag on the consumer: checkpointed with correlation IDs the source is exactly-once, without them it is at-least-once and failures replay messages. The rest of the pipeline was never exactly-once anyway — the JDBC sink batches 100 rows or 10 seconds with three retries, the RabbitMQ sinks get no publisher confirms, and `raw_telemetry` has no unique key ([the sink factory](https://github.com/Gasta88/solar_pumps_iot_data_pipeline/blob/b3e88e1fcd42d175a2b432f5e64f3799e8477887/flink-jobs/telemetry-processor/src/main/java/com/solarpumps/flink/sink/TimescaleDbSinkFactory.java)).

I tested the source half by stopping the TaskManager for half a minute. The job restored from checkpoint 4, taken six seconds before the kill, and came back `RUNNING`. Six readings had been processed and inserted before the failure, then got replayed after recovery and inserted again: two rounds of three pumps at 10:51:28 and 10:51:33. `raw_telemetry` accepted the six duplicate rows without complaint. `aggregated_metrics` has a primary key on window start, pump and size, but its sink does a plain INSERT; my kill missed a collision only because the window had not closed yet. That landmine is armed.[^1]

![RabbitMQ management page for the telemetry.raw queue, showing the ready count and a sawtooth line for unacknowledged messages.]({{ '/assets/img/g2-rabbitmq-queue-depth.png' | relative_url }})

*Figure 4 — `telemetry.raw` ready count is a flat zero; the red sawtooth is unacknowledged messages waiting for the next 60-second checkpoint to release them.*

TimescaleDB is the least surprising component and that is the point. It is Postgres with [three hypertables](https://github.com/Gasta88/solar_pumps_iot_data_pipeline/blob/b3e88e1fcd42d175a2b432f5e64f3799e8477887/config/timescaledb/001_init_schema.sql) for raw readings, aggregates and DLQ records, chunked daily. For this project SQL-native time series beat adding a separate TSDB: one database holds raw rows, rollups and failure records; `psql` and the same Grafana SQL datasource see all of it; there is no second query language or service to operate. I used no compression policy or continuous aggregates yet, despite the architecture doc mentioning them. At one reading every five seconds Postgres was never going to break a sweat.

## When it stops being overkill

The rejected alternative is a single Python process consuming RabbitMQ and writing straight to Postgres: a `pika` loop, the same validator, `psycopg` batched inserts, maybe systemd to restart it. It would be a few dozen lines but it would miss three things I care about here. Event-time windows and late data would have to be kept and closed by hand. Checkpoint recovery would need offsets and state stored somewhere so the consumer could resume without losing or duplicating rows. And the operator graph, metrics and failure history come free with Flink. I also briefly considered Kafka instead of RabbitMQ. Kafka's replayable log is the right tool if you need rewind or partition scaling, but it is another cluster to operate, and my ordering needs were modest enough for one queue and manual acknowledgements. Then why Flink? Because I wanted to learn it. That is a good reason on a portfolio project where the bill is a laptop and the point is the failure modes I got to watch. It is not a requirement at work: "I wanted to learn Flink" does not justify two JVMs and a broker to a team that needs 0.6 messages a second in a table. At work the boring Python consumer wins until volume, replay, windows or late data make it lose.

I would put the rough crossover, held loosely, at a single Python process handling hundreds to low thousands of small rows a second on modest hardware. At a five-second cadence that is something like 1,000 pumps, before Flink's features start earning their keep. My sink batches 100 rows or 10 seconds and never fills a batch at this rate, so every flush comes from the timer. Flink starts paying when I need event-time semantics, replayable state or scaled operators, not merely because the fleet is large.

What is still broken is my tidiness, not the pipeline. Every valid reading is republished to `valid.telemetry` and every rejected one to `dlq.invalid`; neither queue has a consumer or a retention policy, and by the time I took the screenshot the first held 578 messages and was still growing. Checkpoints have the same unfinished edge: they sit in the JobManager's memory, so killing the TaskManager recovers and killing the JobManager does not.[^2] Next time: I break the pumps on purpose and watch which faults the validator catches.

[^1]: On a clean 127-second window the simulator published 75 messages, 0.59 a second; RabbitMQ's API reported 0.60 published and 0.60 delivered. Fault injection is configured at 5% and the run landed near that, so 74 rows were accepted, about 0.58 a second. The duplicate query grouped `raw_telemetry` by `(pump_id, time)` and found six groups with two rows each.

[^2]: The job enables checkpointing programmatically with `env.enableCheckpointing(60_000)`. No externalized checkpoint storage or retention is configured on Flink 1.18.1, so state lands in JobManager heap memory. `config/flink/flink-conf.yaml` has checkpoint keys too, but Compose does not mount that file; `FLINK_PROPERTIES` sets RPC, memory and metrics only.
