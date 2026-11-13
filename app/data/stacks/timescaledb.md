# TimescaleDB (time-series on PostgreSQL)
tags: timescaledb, timescale, hypertable, time series, timeseries postgres
detect: docker-compose.yml:timescale
tools: psql
scaffold: docker run -d --name {name}-tsdb -e POSTGRES_PASSWORD=change-me -p 5432:5432 timescale/timescaledb:latest-pg16
verify:

## Use it for
- Time-series that also needs normal SQL joins with business tables (readings ↔ devices ↔ customers) in one PostgreSQL.

## Data design
- `CREATE TABLE readings (time timestamptz NOT NULL, device_id bigint, value double precision, ...); SELECT create_hypertable('readings','time');`
- Index (device_id, time DESC); continuous aggregates for hourly/daily rollups; compression policy for old chunks (e.g. after 7 days); retention policy (drop raw after N days).
- All PostgreSQL rules apply (migrations, pooling, least privilege).

## Gotchas
- Unique constraints must include the time column; very small chunk intervals hurt — size chunks so recent data fits in memory.
