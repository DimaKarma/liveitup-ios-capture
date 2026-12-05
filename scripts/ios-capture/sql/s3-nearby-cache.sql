-- Shoot-day check of the New York Home tile (audit F6). ONE read-only SELECT. Home reads nearby_events_cache per (tile, source) and WRITES
-- a row on a miss (a user-equivalent write). Fresh rows mean the first Home load of the run writes nothing; stale or absent rows mean it
-- warms the tile, and that is recorded in the run notes. The key is '<version>|<lat>,<lon>,r<radius>' with the tile centre rounded to 0.1.
select grid_key, source, fetched_at, expires_at, expires_at > now() as fresh, truncated,
       case when jsonb_typeof(events) = 'array' then jsonb_array_length(events) end as n_events
  from nearby_events_cache
 where grid_key like '%|40.%,-7_.%'
 order by grid_key, source
 limit 100
