import os
import sys
from playwright.sync_api import sync_playwright

APP_URL = os.environ.get("STREAMLIT_APP_URL", "").strip()
WAKE_BUTTON_TEXT = "Yes, get this app back up!"


def _find_wake_button(page):
    """Checks the main page and any iframes for Streamlit's wake-up button."""
    for frame in page.frames:
        btn = frame.get_by_role("button", name=WAKE_BUTTON_TEXT)
        if btn.count() > 0:
            try:
                if btn.first.is_visible():
                    return btn.first
            except Exception:
                continue
    return None


def _is_app_loaded(page) -> bool:
    """Checks whether the live Streamlit app container is mounted."""
    for frame in page.frames:
        try:
            if (
                frame.locator(
                    "[data-testid='stApp'], [data-testid='stAppViewContainer']"
                ).count()
                > 0
            ):
                return True
        except Exception:
            continue
    return False


def keep_app_awake(url: str) -> None:
    if not url:
        print("Error: STREAMLIT_APP_URL is empty or not set.")
        sys.exit(1)

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": 1280, "height": 800})
        page = context.new_page()

        try:
            print(f"Opening {url} ...")
            page.goto(url, wait_until="domcontentloaded", timeout=60000)

            # Give Streamlit JS/WebSocket or the sleep screen time to render
            page.wait_for_timeout(15000)

            # Poll briefly in case either the sleep screen or the app loads slowly
            for check in range(6):
                wake_btn = _find_wake_button(page)
                if wake_btn is not None:
                    print("App is sleeping. Clicking wake-up button...")
                    wake_btn.click()

                    # Wait up to 2 minutes for the app to finish booting
                    for attempt in range(12):
                        page.wait_for_timeout(10000)
                        if _find_wake_button(page) is None and _is_app_loaded(page):
                            print("App woke up and loaded successfully.")
                            page.wait_for_timeout(5000)
                            return
                        print(f"Waiting for app to wake... ({attempt + 1}/12)")

                    print("Error: Clicked wake-up button, but app did not load in time.")
                    sys.exit(1)

                if _is_app_loaded(page):
                    print("App is already awake. Holding session briefly...")
                    page.wait_for_timeout(10000)
                    print("Keep-alive visit completed.")
                    return

                page.wait_for_timeout(5000)

            # Final fallback check for text match if button role changed
            body_text = page.inner_text("body").lower()
            if "get this app back up" in body_text or "gone to sleep" in body_text:
                page.locator("button", has_text="get this app back up").first.click()
                page.wait_for_timeout(60000)
                print("Triggered wake-up button via fallback selector.")
            else:
                print("Page loaded without sleep screen.")
        finally:
            browser.close()


if __name__ == "__main__":
    keep_app_awake(APP_URL)