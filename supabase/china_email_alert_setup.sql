-- Run only in the existing Supabase project after testing on a disposable copy.
-- Creates empty independent tables and copies current application functions;
-- does not alter CHNscraping data, functions, or cron jobs.
begin;

create table public.china_email_alert_articles
  (like public.chnscraping_articles including all);
create table public.china_email_alert_crawl_jobs
  (like public.chnscraping_crawl_jobs including all);
create table public.china_email_alert_article_urls
  (like public.chnscraping_article_urls including all);
create table public.china_email_alert_article_versions
  (like public.chnscraping_article_versions including all);
create table public.china_email_alert_discovery_records
  (like public.chnscraping_discovery_records including all);
create table public.china_email_alert_alert_subscriptions
  (like public.chnscraping_alert_subscriptions including all);
create table public.china_email_alert_alert_creation_limits
  (like public.chnscraping_alert_creation_limits including all);
create table public.china_email_alert_alert_recipients
  (like public.chnscraping_alert_recipients including all);
create table public.china_email_alert_alert_confirmation_limits
  (like public.chnscraping_alert_confirmation_limits including all);

alter table public.china_email_alert_article_urls
  add foreign key (article_id) references public.china_email_alert_articles(id) on delete cascade;
alter table public.china_email_alert_article_versions
  add foreign key (article_id) references public.china_email_alert_articles(id) on delete cascade;
alter table public.china_email_alert_discovery_records
  add foreign key (article_id) references public.china_email_alert_articles(id) on delete set null,
  add foreign key (crawl_job_id) references public.china_email_alert_crawl_jobs(id) on delete set null;
alter table public.china_email_alert_alert_subscriptions
  add foreign key (owner_user_id) references auth.users(id) on delete cascade;
alter table public.china_email_alert_alert_recipients
  add foreign key (subscription_id) references public.china_email_alert_alert_subscriptions(id) on delete cascade;

do $$
declare
  object_name text;
  original_function regprocedure;
  definition text;
begin
  foreach object_name in array array[
    'articles', 'crawl_jobs', 'article_urls', 'article_versions',
    'discovery_records', 'alert_subscriptions', 'alert_creation_limits',
    'alert_recipients', 'alert_confirmation_limits'
  ] loop
    execute format('alter table public.%I enable row level security', 'china_email_alert_' || object_name);
    execute format('revoke all on public.%I from public, anon, authenticated', 'china_email_alert_' || object_name);
    execute format('grant all on public.%I to service_role', 'china_email_alert_' || object_name);
  end loop;

  foreach original_function in array array[
    'public.chnscraping_evaluate_article_search(jsonb,text,text,boolean)'::regprocedure,
    'public.chnscraping_list_articles(jsonb,boolean,text,timestamptz,timestamptz,integer,integer)'::regprocedure,
    'public.chnscraping_create_alert_subscription(text,text,text,text,time,smallint,text[],timestamptz,uuid,integer)'::regprocedure,
    'public.chnscraping_claim_due_alerts(integer)'::regprocedure,
    'public.chnscraping_sync_alert_recipients()'::regprocedure,
    'public.chnscraping_claim_alert_confirmation(uuid,uuid,text)'::regprocedure,
    'public.search_articles(text,text,integer)'::regprocedure
  ] loop
    definition := pg_get_functiondef(original_function);
    definition := replace(definition, 'chnscraping_', 'china_email_alert_');
    if original_function = 'public.search_articles(text,text,integer)'::regprocedure then
      definition := replace(definition, 'public.search_articles(', 'public.china_email_alert_search_articles(');
    end if;
    execute definition;
  end loop;
end;
$$;

create trigger china_email_alert_sync_alert_recipients
after insert or update of emails on public.china_email_alert_alert_subscriptions
for each row execute function public.china_email_alert_sync_alert_recipients();

revoke all on function public.china_email_alert_evaluate_article_search(jsonb,text,text,boolean) from public, anon, authenticated;
revoke all on function public.china_email_alert_list_articles(jsonb,boolean,text,timestamptz,timestamptz,integer,integer) from public, anon, authenticated;
revoke all on function public.china_email_alert_create_alert_subscription(text,text,text,text,time,smallint,text[],timestamptz,uuid,integer) from public, anon, authenticated;
revoke all on function public.china_email_alert_claim_due_alerts(integer) from public, anon, authenticated;
revoke all on function public.china_email_alert_claim_alert_confirmation(uuid,uuid,text) from public, anon, authenticated;
revoke all on function public.china_email_alert_sync_alert_recipients() from public, anon, authenticated;
revoke all on function public.china_email_alert_search_articles(text,text,integer) from public, anon, authenticated;
grant execute on function public.china_email_alert_evaluate_article_search(jsonb,text,text,boolean) to service_role;
grant execute on function public.china_email_alert_list_articles(jsonb,boolean,text,timestamptz,timestamptz,integer,integer) to service_role;
grant execute on function public.china_email_alert_create_alert_subscription(text,text,text,text,time,smallint,text[],timestamptz,uuid,integer) to service_role;
grant execute on function public.china_email_alert_claim_due_alerts(integer) to service_role;
grant execute on function public.china_email_alert_claim_alert_confirmation(uuid,uuid,text) to service_role;
grant execute on function public.china_email_alert_search_articles(text,text,integer) to service_role;

commit;
