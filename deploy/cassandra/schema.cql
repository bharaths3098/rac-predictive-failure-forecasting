-- Time-series state for the predictive-maintenance service (slide 12/15).
-- Partitioned by asset and day so that partitions stay bounded (<~100 MB) at 1 Hz telemetry.
CREATE KEYSPACE IF NOT EXISTS rac
  WITH replication = {'class': 'SimpleStrategy', 'replication_factor': 1};

CREATE TABLE IF NOT EXISTS rac.telemetry (
    asset   text,
    day     date,
    ts      timestamp,
    cycle   bigint,
    op      list<double>,
    sensors list<double>,
    PRIMARY KEY ((asset, day), ts)
) WITH CLUSTERING ORDER BY (ts DESC)
  AND default_time_to_live = 7776000   -- 90 days
  AND compaction = {'class': 'TimeWindowCompactionStrategy', 'compaction_window_unit': 'DAYS', 'compaction_window_size': 1};

CREATE TABLE IF NOT EXISTS rac.predictions (
    asset  text,
    day    date,
    ts     timestamp,
    cycle  bigint,
    risk   double,
    rul    double,
    alert  text,
    PRIMARY KEY ((asset, day), ts)
) WITH CLUSTERING ORDER BY (ts DESC)
  AND default_time_to_live = 7776000;

CREATE TABLE IF NOT EXISTS rac.alerts (
    tenant text,
    day    date,
    ts     timestamp,
    asset  text,
    level  text,
    risk   double,
    rul    double,
    PRIMARY KEY ((tenant, day), ts, asset)
) WITH CLUSTERING ORDER BY (ts DESC, asset ASC);
