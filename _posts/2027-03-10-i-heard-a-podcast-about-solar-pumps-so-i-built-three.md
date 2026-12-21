---
title: "My solar pumps worked at midnight"
date: 2027-03-10
project: "solar_pumps_iot_data_pipeline"
type: "decision"
tags: ["iot", "simulation", "docker", "timezones"]
---

A podcast about solar pumps left me with a question that was not really about pumps. I was listening to *What's Your Problem?* and their episode with Samir Ibrahim about building SunCulture, a solar irrigation company in Kenya.[^1] The business story mostly went over my head. What stuck was the data problem underneath it: how do you monitor thousands of pumps spread across thousands of kilometres over patchy connections, and know which one stopped working?

I did not want to sell pumps. I wanted to build the thing that tells you the pump stopped working. So I built three fake ones in Kenya.

## Three fake pumps

I did not go looking for real data. I should say that honestly: I never checked whether a public solar-pump dataset existed. Maybe a good one does, but I never gave it a fair chance. I built the simulator instead. I wanted control over how much data arrived, how clean it was, and the ability to inject anomalies on purpose. The simulator also let me practise a small pile of microservices at once: a data generator, a broker, a processor, a database, dashboards and monitoring, all wired together with Docker Compose.

I defined three pumps in [the simulator config](https://github.com/Gasta88/solar_pumps_iot_data_pipeline/blob/b3e88e1fcd42d175a2b432f5e64f3799e8477887/config/simulator/config.yaml): one in Nairobi, one in Kisumu, one in Mombasa. Each publishes a reading about every five seconds.

![Nairobi, Kisumu and Mombasa marked on a simple map of Kenya.]({{ '/assets/img/g1-map.svg' | relative_url }})

*Figure 1 — Three fake pumps, one per Kenyan city. The coordinates are real; the pumps are not.*

Each pump is a small physics-shaped toy. The sun is a half-sine curve between 06:00 and 18:00, peaking at noon, with random noise on top ([the solar model](https://github.com/Gasta88/solar_pumps_iot_data_pipeline/blob/b3e88e1fcd42d175a2b432f5e64f3799e8477887/simulator/solar.py)). Irradiance drives the panel current and power; power drives RPM, flow rate and discharge pressure ([the generator](https://github.com/Gasta88/solar_pumps_iot_data_pipeline/blob/b3e88e1fcd42d175a2b432f5e64f3799e8477887/simulator/telemetry.py)). It is not a hydraulic model. It is a believable shape with the right column names.

A reading from the running simulator looks like this, trimmed to a readable subset:

```json
{
  "pump_id": "PUMP_001",
  "timestamp": "2026-03-12T21:00:00.000Z",
  "location": {"region": "Nairobi", "latitude": -1.286389, "longitude": 36.817223},
  "solar_panel": {"irradiance_w_m2": 713.7, "power_w": 306.6, "voltage_v": 47.9},
  "pump": {"rpm": 1888, "flow_rate_lpm": 86.0, "discharge_pressure_bar": 2.41},
  "system": {"status": "OPERATIONAL", "operating_hours": 1051.71, "error_code": 0},
  "environment": {"ambient_temperature_c": 31.1, "humidity_percent": 70.3}
}
```

Notice the timestamp: 21:00 UTC. In Nairobi that is midnight.

## The sun runs on UTC

The first evening I ran the simulator, I got a dead fleet. It was 22:00 in Italy, which is 21:00 UTC, and every pump reported zero irradiance and `STANDBY`. Nothing was broken. The simulator's sun had gone down at 18:00 UTC (19:00 in Italy, 21:00 in Nairobi) and the code was doing exactly what it said.

I wanted a demo that worked after dinner, so I wrapped the night hours back into the day: `hour = ((hour - 6) % 12) + 6`.[^2] At 22:00 in Italy (21:00 UTC), the simulator's clock read 09:00. Three pumps started pumping. In Nairobi it was midnight.

That is how the title happened. It is also only half the bug. When I plotted a full day of irradiance, the wrapped clock did not just fill the night with daylight; it gave the sun a second noon. At midnight in Nairobi the simulator believes it is 09:00 and reports about 778 W/m². Its second noon lands at 03:00; the original noon is at 15:00.

![Two 24-hour irradiance curves in Nairobi time: the unwrapped curve peaks once at 15:00; the wrapped curve peaks at both 03:00 and 15:00.]({{ '/assets/img/g1-solar-curves.svg' | relative_url }})

*Figure 2 — In Nairobi time, the wrapped clock turns midnight into 09:00 and adds a noon at 03:00.*

The larger issue is that the whole sun runs on UTC. The generator takes the current UTC time and reads `dt.hour` without converting it to local solar time. The coordinates are stored in every message, but they never touch the sun. All three sites get sunrise at 06:00 UTC (09:00 in Nairobi) and noon at 12:00 UTC (15:00 in Nairobi).

A real solar noon in Kenya is closer to 12:30 local time, not 15:00.[^3] My sun is about two and a half hours late, and it rises at the same minute in Mombasa and Kisumu even though their longitudes differ by almost five degrees. The simulation looked convincing: three smooth curves climbing and falling like a solar farm.

In the final version, [the config](https://github.com/Gasta88/solar_pumps_iot_data_pipeline/blob/b3e88e1fcd42d175a2b432f5e64f3799e8477887/config/simulator/config.yaml) has an `always_daytime` flag, defaulting to `true`; set it to `false` and the night hours return a flat zero. That is the right shape for a demo: I can choose whether the pumps work at midnight, instead of discovering it by accident. The code now also has [tests](https://github.com/Gasta88/solar_pumps_iot_data_pipeline/blob/b3e88e1fcd42d175a2b432f5e64f3799e8477887/simulator/tests/test_solar.py) that lock in both behaviours.

But the flag doesn't control when the sun sets. There is no timezone per site, no longitude term, no local solar time, no seasons. One clock covers the whole map. Turning the wrap off gives a dark pump at midnight in Nairobi; turning it on gives two noons. Neither option is ideal.

The pipeline behind the fake pumps is the part I actually wanted to build: a Python simulator publishing to RabbitMQ, an Apache Flink job validating and aggregating the stream, TimescaleDB storing it, and Grafana drawing it. All of it comes up with Docker Compose.

![The main pipeline path: simulator to RabbitMQ, Flink, TimescaleDB and Grafana.]({{ '/assets/img/g1-pipeline.svg' | relative_url }})

*Figure 3 — The happy path from fake pump to dashboard.*

What is still broken is the model, not the plumbing: my sun does not know where Kenya is. The next post is about the pipeline itself: why I used Flink for three pumps, and what that choice bought me and cost me.

[^1]: The episode is [“From Solar Pumps to Everything: Building a Market from Scratch”](https://www.pushkin.fm/podcasts/whats-your-problem/from-solar-pumps-to-everything-building-a-market-from-scratch) on *What's Your Problem?* with Samir Ibrahim of [SunCulture](https://www.linkedin.com/company/sunculture-kenya-limited/). The episode was the prompt; the repository is mine and does not reflect their stack.

[^2]: At 22:00 CET (21:00 UTC), it is 00:00 in Nairobi. With `noise_std=0`, `solar_irradiance()` returns 0 W/m² with `always_daytime=False` and 777.8 W/m² with `always_daytime=True`. The figures use `noise_std=0`; the live simulator adds Gaussian noise.

[^3]: By longitude alone, with the timezone's 45°E central meridian, solar noon is roughly 12:21 in Mombasa, 12:33 in Nairobi and 12:41 in Kisumu.
