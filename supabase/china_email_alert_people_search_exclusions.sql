-- Run once in the existing Supabase project after china_email_alert_setup.sql.
begin;

create table public.china_email_alert_people_search_exclusions (
  term text primary key check (length(btrim(term)) > 0)
);

alter table public.china_email_alert_people_search_exclusions enable row level security;
revoke all on public.china_email_alert_people_search_exclusions from public, anon, authenticated;
grant all on public.china_email_alert_people_search_exclusions to service_role;

commit;
