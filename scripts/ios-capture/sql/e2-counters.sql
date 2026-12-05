-- Anonymous funnel counters a run moves (audit F4: POST /v1/app-count). ONE read-only SELECT, run BEFORE and AFTER a run.
-- The counters are global (every reader), so the difference is an UPPER bound for the run, read it with that in mind.
-- Tables: screen_view_counts (day, screen, views), push_optin_counts (day, platform, step, n). A run never turns alerts on, so a change in
-- push_optin_counts other than offer-declined / offer-shown on platform ios needs a look.
select 'screen_view' as kind, day::text as day, screen as key, views as n
  from screen_view_counts
 where day >= current_date - 1
union all
select 'push_optin', day::text, platform || '/' || step, n
  from push_optin_counts
 where day >= current_date - 1
 order by 1, 2, 3
 limit 200
