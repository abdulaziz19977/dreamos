# InfluxDB (time-series)
tags: influxdb, influx, time series, timeseries, iot, sensor data, telegraf, grafana
detect: docker-compose.yml:influxdb
tools: influx
scaffold: docker run -d --name {name}-influx -p 8086:8086 influxdb:2
verify:

## Use it for
- High-volume time-stamped data: sensor/IoT readings, server metrics, live counters. Business records (users, orders, invoices) stay in PostgreSQL/MSSQL.

## Data design
- Measurement = what (temperature, cpu); tags = indexed low-cardinality labels (device_id, site, shop_id); fields = values (not indexed); timestamp in UTC with the right precision.
- Never put high-cardinality values (user ids per request, order numbers, random ids) in tags — it explodes series cardinality.
- Retention policies/buckets per data age (raw 30 days, downsampled 1 year) + tasks for downsampling.

## Code
- Official client (Go/Python/Node/.NET/Java) with batched, async writes; line protocol; tokens scoped per bucket (write-only for devices).
- Dashboards: Grafana or the app's own charts reading aggregated queries (Flux/InfluxQL/SQL in v3).

## Gotchas
- Writes with wrong precision land in 1970/the future; duplicates (same series + time) overwrite.
