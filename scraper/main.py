"""Run alert-driven search and extraction."""
import argparse

from .search_and_scrape import main


if __name__ == "__main__":
    argparse.ArgumentParser(description="Search active alerts and extract results").parse_args()
    raise SystemExit(main())
