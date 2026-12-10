# China Email Alert

This project searches publisher sites using active alert terms and stores
matching articles for the existing private archive and email-alert interface.
It uses separate `china_email_alert_*` tables and functions in the existing
Supabase project; existing `chnscraping_*` data and schedules are not changed.
New subscriptions and articles start empty.

## Database setup

`supabase/china_email_alert_setup.sql` creates the new objects by copying the
structure and current application functions from the existing CHNscraping
schema. It does not copy data. It requires the existing schema through migration
017, and must be run only once. The historical files in `supabase/migrations`
belong to CHNscraping and must not be replayed against the shared project.

The setup and isolation checks were exercised locally in a
PostgreSQL-compatible test database using reconstructed migrations, with a
substitute for PGroonga. Run the setup in the intended Supabase project, then
immediately run
`supabase/tests/china_email_alert_setup.sql` before creating any new data.
Do not deploy or use this copy until both succeed.

Then run `supabase/china_email_alert_people_search_exclusions.sql` once in the
same Supabase project. This is a separate additive setup script; do not rerun
the original setup script on an existing installation.

## Search and extraction

The manual workflow searches each distinct active alert operand, keeping up to
30 results per operand per source (set `SEARCH_RESULTS_PER_TERM` to override).
The complete Boolean expression is evaluated against extracted articles when
searching or sending an alert. Search result order is the publisher's order:
Beijing News and Cankaoxiaoxi use newest-first.

- Beijing News: public search API; article extraction follows its robots rules.
- Cankaoxiaoxi: public search API; article extraction follows its robots rules.
- People's Daily: active terms are searched by default over **unencrypted
  HTTP**, so terms from all users may be visible on the network. An operator
  can exclude exact, case-sensitive alert operands for all users in Supabase:

  ```sql
  insert into public.china_email_alert_people_search_exclusions (term)
  values ('sensitive term')
  on conflict (term) do nothing;
  ```

  Delete the row to allow that operand again. Exclusions apply only to
  People's Daily, not other sources; excluded operands are reported as
  incomplete. Changes take effect on the next discovery run. If exclusions
  cannot be loaded, People's Daily discovery fails without sending any terms.
  The former `PEOPLE_PUBLIC_SEARCH_TERMS` environment variable is no longer used.
  The search host currently returns HTML rather than a robots.txt file; the
  robots parser finds no rules in that response. Search follows any applicable
  parsed rules and crawl delay. Results are ordered by the publisher's default
  relevance ranking, not necessarily newest-first.
- Xinhua and Guangming are excluded.

Failed or restricted extraction and incomplete discovery are recorded in the
new crawl jobs. Emails warn when a source has incomplete or stale coverage.
No email is sent when there are no matching articles. Extraction processes
records in batches of 1,000 and continues until fewer remain, with a safety
limit that reports an error if processing cannot finish.

```powershell
python -m scraper.search_and_scrape
```

The search workflow is manual only. In GitHub repository **Settings > Secrets
and variables > Actions**, configure:

- Repository secrets `SUPABASE_URL`, `SUPABASE_SERVICE_KEY`, and
  `ALERTS_CRON_SECRET`.
- Repository variable `ALERTS_SITE_URL`: the deployed site's HTTPS base URL,
  without a trailing slash (for example, `https://your-site.example`).
- Optionally, repository variable `SEARCH_RESULTS_PER_TERM`.

Configure the same `ALERTS_CRON_SECRET` and `ALERTS_SITE_URL` in the web
deployment environment and redeploy after changes. The workflow fails at
delivery if the GitHub variable or secret is missing. New GitHub and Netlify
projects and daily scheduling must be configured separately. Do not reuse the
original project's dispatch schedule or alert-delivery endpoint.

## Tests

```powershell
python -m unittest discover -s scraper -t . -p 'test_*.py'
node --test web\tests\*.test.cjs
npm --prefix web run lint
npm --prefix web run build
```

The unit tests use mocks and do not verify SQL, Supabase permissions or live
email delivery. See `web/README.md` for authentication and email configuration.
