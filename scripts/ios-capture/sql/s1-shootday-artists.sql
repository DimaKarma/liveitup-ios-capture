-- Shoot-day re-read of the three store artists (audit F6). ONE read-only SELECT, run by the lead through the production read tool.
-- Every row must have margin_ok = true and withdrawn = false. same_name_rows > 1 means a namesake exists: read the ids before the run.
-- The two literals marked below must equal RELEASE_DAY and MARGIN_DAYS in facts.env: tools/check_facts.py --live compares them.
with p as (
  select date '2026-12-20' as release_day,  -- RELEASE_DAY
         28 as margin_days                  -- MARGIN_DAYS
), named as (
  select a.id, a.canonical_name,
         count(*) over (partition by lower(a.canonical_name)) as same_name_rows
    from artists a
   where a.merged_into is null
     and a.hidden_reason is null
     and lower(a.canonical_name) in ('future palace', 'lakeview', 'john scofield', 'twrp')
), up as (
  select n.canonical_name, n.id as artist_id, n.same_name_rows, ea.role, e.id as event_id, e.local_date,
         to_char(e.local_date, 'Dy') as weekday, e.withdrawn_at is not null as withdrawn,
         v.name as venue, v.city, v.country_code, e.price_min, e.price_max, e.price_currency,
         row_number() over (partition by n.id order by e.starts_at_utc, e.id) as rn,
         count(*) over (partition by n.id) as n_upcoming
    from named n
    join event_artists ea on ea.artist_id = n.id
    join events e on e.id = ea.event_id
    join venues v on v.id = e.venue_id
   where e.withdrawn_at is null
     and e.starts_at_utc > now()
)
select up.canonical_name, up.artist_id, up.same_name_rows, up.role, up.event_id, up.local_date, up.weekday, up.withdrawn,
       up.venue, up.city, up.country_code, up.price_min, up.price_max, up.price_currency, up.rn, up.n_upcoming,
       (up.local_date - p.release_day) as days_after_release,
       (up.local_date - p.release_day) >= p.margin_days as margin_ok,
       (up.event_id::text = 'ad00df11-338f-5dab-8921-4a229fa04871') as is_store_show
  from up cross join p
 where up.rn <= 3
 order by up.canonical_name, up.artist_id, up.rn
 limit 100
