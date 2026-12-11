select 'screen_view' as kind, day::text as day, screen as key, views as n
  from screen_view_counts
 where day >= current_date - 1
union all
select 'push_optin', day::text, platform || '/' || step, n
  from push_optin_counts
 where day >= current_date - 1
 order by 1, 2, 3
 limit 200
