-- Run immediately after setup, before creating any new application data.
begin;

do $$
declare
  name text;
  relation regclass;
  record_count bigint;
  function_name text;
  function_oid regprocedure;
begin
  foreach name in array array[
    'articles', 'crawl_jobs', 'article_urls', 'article_versions',
    'discovery_records', 'alert_subscriptions', 'alert_creation_limits',
    'alert_recipients', 'alert_confirmation_limits'
  ] loop
    relation := to_regclass('public.china_email_alert_' || name);
    if relation is null then
      raise exception 'Missing new table: %', name;
    end if;
    if to_regclass('public.chnscraping_' || name) is null then
      raise exception 'Missing original table: %', name;
    end if;
    execute format('select count(*) from %s', relation) into record_count;
    if record_count <> 0 then
      raise exception 'New table is not empty: %', name;
    end if;
    if not (select relrowsecurity from pg_class where oid = relation) then
      raise exception 'RLS is disabled on %', relation;
    end if;
    if has_table_privilege('anon', relation, 'select')
       or has_table_privilege('authenticated', relation, 'select')
       or not has_table_privilege('service_role', relation, 'select') then
      raise exception 'Unexpected table privileges on %', relation;
    end if;
  end loop;

  foreach function_name in array array[
    'public.china_email_alert_evaluate_article_search(jsonb,text,text,boolean)',
    'public.china_email_alert_list_articles(jsonb,boolean,text,timestamptz,timestamptz,integer,integer)',
    'public.china_email_alert_create_alert_subscription(text,text,text,text,time,smallint,text[],timestamptz,uuid,integer)',
    'public.china_email_alert_claim_due_alerts(integer)',
    'public.china_email_alert_sync_alert_recipients()',
    'public.china_email_alert_claim_alert_confirmation(uuid,uuid,text)',
    'public.china_email_alert_search_articles(text,text,integer)'
  ] loop
    function_oid := to_regprocedure(function_name);
    if function_oid is null then
      raise exception 'Missing new function: %', function_name;
    end if;
    if pg_get_functiondef(function_oid) like '%chnscraping_%' then
      raise exception 'New function references original objects: %', function_name;
    end if;
    if has_function_privilege('anon', function_oid, 'execute')
       or has_function_privilege('authenticated', function_oid, 'execute') then
      raise exception 'Unexpected function privileges: %', function_name;
    end if;
  end loop;
end;
$$;

rollback;
