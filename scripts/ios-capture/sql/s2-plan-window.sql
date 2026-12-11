-- Shoot-day check of the plan window (audit F6, scenario Q14). ONE read-only SELECT. Shows, per day of the plan window around New York,
-- how many live shows exist and how many carry a price at or under 5 or in a currency other than USD (the OCR price gate fires on
-- those). If priced_le5_or_free > 0 on a day that the list can show first, re-plan with the fallback window; never edit a frame.
-- The two literals marked below must equal PLAN_FROM_DAY and PLAN_TO_DAY in facts.env: tools/check_facts.py compares them.
with v as (
  select id from venues
   where lat is not null and lon is not null and not (lat = 0 and lon = 0)
     and lat between 40.2 and 41.2 and lon between -74.7 and -73.3
     and 111.195 * sqrt(power(lat - 40.7128, 2) + power((lon + 74.0060) * 0.7578, 2)) <= 50
), ev as (
  select e.id, e.local_date, e.price_min, e.price_currency
    from events e join v on v.id = e.venue_id
   where e.withdrawn_at is null
     and e.local_date >= date '2027-02-13'  -- PLAN_FROM_DAY
     and e.local_date <= date '2027-02-19'  -- PLAN_TO_DAY
     and exists (select 1 from event_artists ea join artists a on a.id = ea.artist_id where ea.event_id = e.id and a.hidden_reason is null)
)
select ev.local_date, to_char(ev.local_date, 'Dy') as weekday,
       count(*) as total,
       count(*) filter (where ev.price_min is not null) as priced,
       count(*) filter (where ev.price_min is not null and ev.price_min <= 5) as priced_le5_or_free,
       count(*) filter (where ev.price_min is not null and ev.price_currency <> 'USD') as priced_non_usd
  from ev
 group by ev.local_date
 order by ev.local_date
 limit 100
