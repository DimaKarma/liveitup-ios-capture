with picks as (
  select e.id, e.local_date, e.starts_at_utc, e.withdrawn_at, e.price_min, e.price_max, e.price_currency, e.price_type,
         e.price_est_min, e.price_est_currency, v.name as venue, v.city, v.country_code, v.lat, v.lon, v.nearest_iata
  from events e join venues v on v.id = e.venue_id
  where e.id in ('fb2f91ca-108f-5fe5-9f4e-164d6eb15154', '69369c36-556a-58cc-b7c5-d0cd33506422')
)
select p.id, p.local_date, p.withdrawn_at, p.price_min, p.price_max, p.price_currency, p.price_type, p.price_est_min, p.price_est_currency,
       p.venue, p.city, p.country_code, (p.lat is not null) as venue_located, p.nearest_iata,
       a.canonical_name as artist, ea.role,
       (select min(e2.local_date) from event_artists ea2 join events e2 on e2.id = ea2.event_id
         where ea2.artist_id = ea.artist_id and e2.withdrawn_at is null and e2.starts_at_utc > now()) as artist_first_upcoming,
       (select count(*) from event_artists ea3 join events e3 on e3.id = ea3.event_id
         where ea3.artist_id = ea.artist_id and e3.withdrawn_at is null and e3.starts_at_utc > now()) as artist_upcoming_count,
       now() as read_at
from picks p join event_artists ea on ea.event_id = p.id join artists a on a.id = ea.artist_id
order by p.local_date, ea.role

limit 50
