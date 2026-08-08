-- Oil Spill Guardian - PostgreSQL bootstrap
--
-- The postgis/postgis image already enables the PostGIS extension on the
-- default template, so this is a safety net. The IF NOT EXISTS guard makes it
-- safe to run against any image/version without erroring.
CREATE EXTENSION IF NOT EXISTS postgis;
