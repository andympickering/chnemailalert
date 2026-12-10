"""Extract articles from pending publisher discoveries."""
import argparse
import sys

from dotenv import load_dotenv
from pathlib import Path

from .adapters.bjnews import BjnewsAdapter
from .adapters.cankaoxiaoxi import CankaoxiaoxiAdapter
from .adapters.people import PeopleAdapter
from .rss_discovery import (
    ARTICLE_USER_AGENT,
    BJNEWS_ARTICLE_USER_AGENT,
    ProcessStats,
    SupabaseRest,
    alternate_people_domain_url,
    process_discoveries,
    utc_now,
)


MAX_RECORDS = 1000
JOBS_TABLE = "china_email_alert_crawl_jobs"
SOURCE_ADAPTERS = {
    "people": (PeopleAdapter, ARTICLE_USER_AGENT, alternate_people_domain_url),
    "bjnews": (BjnewsAdapter, BJNEWS_ARTICLE_USER_AGENT, None),
    "cankaoxiaoxi": (
        CankaoxiaoxiAdapter,
        CankaoxiaoxiAdapter.USER_AGENT,
        None,
    ),
}
SEARCH_SOURCES = {"people", "bjnews", "cankaoxiaoxi"}

load_dotenv(Path(__file__).resolve().parents[1] / ".env", override=True)


def _run_batch(source: str) -> int:
    job = None
    supabase = None
    try:
        try:
            adapter_type, user_agent, alternate_url_for = SOURCE_ADAPTERS[source]
        except KeyError as error:
            raise ValueError(f"Unsupported extraction source: {source}") from error

        supabase = SupabaseRest()
        if source in SEARCH_SOURCES:
            records = supabase.find_pending_records(MAX_RECORDS, source, "search")
        else:
            records = supabase.find_pending_records(MAX_RECORDS, source)
        if not records:
            print(f"No eligible {source} discoveries to process.")
            return 0

        started_at = utc_now()
        job_rows = supabase.request(
            "POST",
            JOBS_TABLE,
            payload=[
                {
                    "source": source,
                    "job_type": "manual",
                    "crawl_type": "extraction",
                    "status": "running",
                    "discovered_count": len(records),
                    "started_at": started_at,
                }
            ],
            params={"select": "id"},
            prefer="return=representation",
        )
        if not job_rows or not job_rows[0].get("id"):
            raise RuntimeError("Supabase did not return the crawl job ID")
        job = job_rows[0]["id"]
        processed_count = 0

        def update_progress(record: dict, stats: ProcessStats) -> None:
            nonlocal processed_count
            processed_count += 1
            supabase.request(
                "PATCH",
                JOBS_TABLE,
                params={"id": f"eq.{job}"},
                payload={
                    "status": "running",
                    "extracted_count": stats.extracted,
                    "duplicate_count": stats.duplicates,
                    "failed_count": stats.failed,
                    "restricted_count": stats.restricted,
                    "last_processed_url": record["discovered_url"],
                    "error_summary": "\n".join(stats.errors)[:1000] or None,
                    "updated_at": utc_now(),
                },
                prefer="return=minimal",
            )
            print(
                f"Processed {processed_count}/{len(records)}: "
                f"{stats.extracted} extracted, {stats.duplicates} duplicates, "
                f"{stats.failed} failed, {stats.restricted} restricted."
            )

        if source == "cankaoxiaoxi":
            adapter = adapter_type(delay_seconds=0, user_agent=user_agent, follow_redirects=False)
        else:
            adapter = adapter_type(delay_seconds=0, user_agent=user_agent)
        try:
            stats = process_discoveries(
                supabase,
                records,
                adapter,
                on_record_complete=update_progress,
                source=source,
                user_agent=user_agent,
                alternate_url_for=alternate_url_for,
            )
        finally:
            adapter.session.close()
        capped = len(records) == MAX_RECORDS
        if capped:
            print(
                f"Warning: {source} extraction reached the {MAX_RECORDS}-record "
                "batch limit; checking for more records.",
                file=sys.stderr,
            )
        supabase.request(
            "PATCH",
            JOBS_TABLE,
            params={"id": f"eq.{job}"},
            payload={
                "status": "partial" if stats.failed or stats.restricted else "completed",
                "extracted_count": stats.extracted,
                "duplicate_count": stats.duplicates,
                "failed_count": stats.failed,
                "restricted_count": stats.restricted,
                "error_summary": "\n".join(stats.errors)[:1000] or None,
                "completed_at": utc_now(),
                "updated_at": utc_now(),
            },
            prefer="return=minimal",
        )
        print(
            f"Manual scrape completed: {len(records)} records, "
            f"{stats.extracted} extracted, {stats.duplicates} duplicates, "
            f"{stats.failed} failed, {stats.restricted} restricted."
        )
        return 2 if capped else 0
    except Exception as error:
        if supabase is not None:
            try:
                failure = {
                    "status": "failed",
                    "error_summary": str(error)[:1000],
                    "completed_at": utc_now(),
                    "updated_at": utc_now(),
                }
                if job is not None:
                    supabase.request(
                        "PATCH", JOBS_TABLE, params={"id": f"eq.{job}"},
                        payload=failure, prefer="return=minimal",
                    )
                else:
                    supabase.request(
                        "POST", JOBS_TABLE,
                        payload=[{
                            **failure, "source": source, "job_type": "manual",
                            "crawl_type": "extraction", "started_at": utc_now(),
                        }],
                        prefer="return=minimal",
                    )
            except Exception as update_error:
                print(f"Could not update failed crawl job: {update_error}", file=sys.stderr)
        print(f"Manual scrape failed: {error}", file=sys.stderr)
        return 1
    finally:
        if supabase is not None:
            supabase.session.close()


def main(source: str = "people") -> int:
    for _ in range(1000):
        result = _run_batch(source)
        if result != 2:
            return result
    print(f"Extraction for {source} exceeded the batch safety limit.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Extract pending discoveries")
    parser.add_argument("--source", choices=sorted(SOURCE_ADAPTERS), default="people")
    sys.exit(main(parser.parse_args().source))
