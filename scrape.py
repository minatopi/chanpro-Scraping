import argparse
import logging
import os
import re
from urllib.parse import urlsplit

from playwright.sync_api import Error as BrowserError
from playwright.sync_api import TimeoutError as BrowserTimeout
from playwright.sync_api import sync_playwright


SELECTORS = (
    ".bubble-element.Text.baTczaP1.bubble-r-vertical-center",
    ".bubble-element.Text.baTczl1.bubble-r-vertical-center",
)
COUNT = re.compile(r"(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)")


class ScrapeError(ValueError):
    pass


def parse_count(text):
    text = text.strip()
    if not COUNT.fullmatch(text):
        raise ValueError("Expected an integer count")
    value = int(text.replace(",", ""))
    if value > 2_147_483_647:
        raise ValueError("Count exceeds PostgreSQL integer range")
    return value


def scrape(page, url):
    if not url:
        raise ScrapeError("Empty program URL")
    url = url.strip()
    try:
        parsed = urlsplit(url)
    except ValueError:
        raise ScrapeError("Invalid program URL") from None
    if parsed.scheme != "https" or parsed.netloc != "chanpro.jp":
        raise ScrapeError("Expected an HTTPS chanpro.jp URL")

    for attempt in range(2):
        stage = "page navigation"
        try:
            response = page.goto(url, wait_until="domcontentloaded")
            if response is None:
                raise ScrapeError("Program page returned no HTTP response")
            if (response.status == 429 or response.status >= 500) and attempt == 0:
                continue
            if not response.ok:
                raise ScrapeError(f"Program page returned HTTP {response.status}")
            counts = []
            for stage, selector in zip(("views", "likes"), SELECTORS):
                page.wait_for_function(
                    """selector => {
                        const element = document.querySelector(selector);
                        return element && /^[0-9][0-9,]*$/.test(element.innerText.trim());
                    }""",
                    arg=selector,
                )
                counts.append(parse_count(page.locator(selector).inner_text()))
            return tuple(counts)
        except BrowserTimeout:
            if attempt == 1:
                raise ScrapeError(f"Timed out waiting for {stage} after two attempts") from None
        except BrowserError:
            if attempt == 1:
                raise ScrapeError(f"Browser error during {stage} after two attempts") from None


def update_users(page, database_url):
    import psycopg

    with psycopg.connect(database_url) as conn:
        users = conn.execute(
            "SELECT id, program_urls FROM public.users WHERE cardinality(program_urls) > 0"
        ).fetchall()
        conn.commit()

        cache = {}
        skipped = 0
        failures = 0
        updated = 0
        for user_id, urls in users:
            for position, url in enumerate(urls, start=1):
                if url not in cache:
                    try:
                        cache[url] = scrape(page, url)
                    except ValueError as exc:
                        logging.warning(
                            "Program scrape failed (user %s, URL position %d): %s",
                            user_id,
                            position,
                            exc,
                        )
                        cache[url] = None
            if any(cache[url] is None for url in urls):
                skipped += 1
                continue

            views, likes = zip(*(cache[url] for url in urls))
            try:
                with conn.transaction():
                    result = conn.execute(
                        """
                        UPDATE public.users
                        SET program_views = %s, program_likes = %s
                        WHERE id = %s AND program_urls = %s
                        """,
                        (list(views), list(likes), user_id, urls),
                    )
                updated += result.rowcount
                skipped += result.rowcount == 0
            except psycopg.Error as exc:
                logging.error("User update failed (SQLSTATE %s)", exc.sqlstate)
                failures += 1

    logging.info("Updated %d user(s). Skipped %d. Database update failures: %d.", updated, skipped, failures)
    return int(failures > 0)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", help="Print counts for one URL without accessing the database")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    database_url = None if args.url else os.environ["DATABASE_URL"]
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page()
        page.set_default_timeout(20_000)
        if args.url:
            views, likes = scrape(page, args.url)
            print(f"program_views={views} program_likes={likes}")
            return 0
        return update_users(page, database_url)


if __name__ == "__main__":
    raise SystemExit(main())
