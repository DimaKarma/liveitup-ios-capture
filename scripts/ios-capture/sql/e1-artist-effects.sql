-- Production effects of a run on the three favourites (audit F4). ONE read-only SELECT: run it BEFORE and AFTER the first full run and diff
-- the two result files. GET /v1/artists/<id>/events is not a read: it runs a Ticketmaster look-up, may re-point links between namesake
-- rows and stores events. Expected: links_all and upcoming_live unchanged or growing by a few rows of the SAME artist, no second
-- artist row with the same name (same_name_rows stays 1), max_event_fetched_at moves to the run time, tm_* counts do not fork.
with named as (
  select a.id, a.canonical_name, a.mbid,
         count(*) over (partition by lower(a.canonical_name)) as same_name_rows
    from artists a
   where a.merged_into is null
     and lower(a.canonical_name) in ('future palace', 'lakeview', 'john scofield', 'twrp')
)
select n.canonical_name, n.id as artist_id, n.same_name_rows,
       (select count(*) from event_artists ea where ea.artist_id = n.id) as links_all,
       (select count(*) from event_artists ea join events e on e.id = ea.event_id
         where ea.artist_id = n.id and e.withdrawn_at is null and e.starts_at_utc > now()) as upcoming_live,
       (select count(*) from event_artists ea where ea.artist_id = n.id and ea.linked_at > now() - interval '1 day') as linked_last_day,
       (select max(e.fetched_at) from event_artists ea join events e on e.id = ea.event_id where ea.artist_id = n.id) as max_event_fetched_at,
       (select count(*) from tm_attractions t
         where t.suggested_artist_id = n.id or (n.mbid is not null and t.mbid::text = n.mbid)) as tm_attractions_rows,
       (select coalesce(sum(cardinality(x.event_ids)), 0) from tm_attraction_event_ids x
         where x.attraction_id in (select t.id from tm_attractions t
                                    where t.suggested_artist_id = n.id or (n.mbid is not null and t.mbid::text = n.mbid))) as tm_attraction_event_ids_total,
       (select max(x.added_at) from tm_attraction_event_ids x
         where x.attraction_id in (select t.id from tm_attractions t
                                    where t.suggested_artist_id = n.id or (n.mbid is not null and t.mbid::text = n.mbid))) as tm_event_ids_added_at
  from named n
 order by n.canonical_name, n.id
 limit 50
