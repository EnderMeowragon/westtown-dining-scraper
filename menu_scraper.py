import json
from pathlib import Path
import re
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup
from playwright.sync_api import (
    BrowserContext,
    Page,
    TimeoutError as PlaywrightTimeoutError,
    sync_playwright,
)


PROJECT_DIR = Path(__file__).resolve().parent
PROFILE_DIR = PROJECT_DIR / "browser" / "profile"
DINING_MENU_URL = (
    "https://westtown.myschoolapp.com/"
    "app/student?svcid=edu#resourceboarddetail/19952"
)
LOGIN_STATE_TIMEOUT_MS = 15_000
MENU_TIMEOUT_MS = 120_000
EMAIL_AUTOFILL_WAIT_MS = 3_000
MENU_KEYWORDS = re.compile(
    r"dining|menu|pdf|meal|food|no records|not available",
    re.IGNORECASE,
)
LOGIN_OR_MENU_READY_JS = """() => {
    const current = new URL(window.location.href);
    const menuPageReady = current.protocol === "https:"
        && current.hostname === "westtown.myschoolapp.com"
        && current.pathname === "/app/student"
        && current.hash === "#resourceboarddetail/19952"
        && document.body !== null
        && document.body.innerText.trim().length > 0;
    const emailInput = document.querySelector("#Username");
    const nextButton = document.querySelector("#nextBtn");
    const loginReady = emailInput !== null
        && nextButton !== null
        && emailInput.getClientRects().length > 0
        && nextButton.getClientRects().length > 0;
    return menuPageReady || loginReady;
}"""
MENU_READY_JS = """() => {
    const current = new URL(window.location.href);
    return current.protocol === "https:"
        && current.hostname === "westtown.myschoolapp.com"
        && current.pathname === "/app/student"
        && current.hash === "#resourceboarddetail/19952"
        && document.body !== null
        && document.body.innerText.trim().length > 0;
}"""


def is_dining_menu_page(url: str) -> bool:
    parsed_url = urlsplit(url)
    return (
        parsed_url.scheme == "https"
        and parsed_url.netloc == "westtown.myschoolapp.com"
        and parsed_url.path == "/app/student"
        and parsed_url.fragment == "resourceboarddetail/19952"
    )


def safe_location(url: str) -> str:
    parsed_url = urlsplit(url)
    fragment = (
        f"#{parsed_url.fragment}"
        if re.fullmatch(r"[A-Za-z0-9_/-]{1,100}", parsed_url.fragment)
        else ""
    )
    return (
        f"{parsed_url.scheme}://{parsed_url.netloc}"
        f"{parsed_url.path}{fragment}"
    )


def summarize_html(
    html: str,
    page_title: str,
    final_location: str,
) -> dict[str, object]:
    soup = BeautifulSoup(html, "html.parser")
    body_text = soup.body.get_text(" ", strip=True) if soup.body else ""
    relevant_text = []
    seen_text = set()
    text_elements = soup.find_all(
        ["h1", "h2", "h3", "h4", "h5", "h6", "p", "li", "a", "button"]
    )
    for element in text_elements:
        text = " ".join(element.get_text(" ", strip=True).split())
        if text and len(text) <= 200 and text not in seen_text:
            if MENU_KEYWORDS.search(text):
                relevant_text.append(text)
                seen_text.add(text)
    relevant_links = []
    for anchor in soup.find_all("a", href=True):
        text = anchor.get_text(" ", strip=True)
        href = urljoin(final_location, anchor["href"])
        if MENU_KEYWORDS.search(text) or MENU_KEYWORDS.search(href):
            relevant_links.append(
                {"text": text, "url": safe_location(href)}
            )

    return {
        "page_title": page_title,
        "final_location": final_location,
        "html_character_count": len(html),
        "element_count": len(soup.find_all(True)),
        "heading_counts": {
            f"h{level}": len(soup.find_all(f"h{level}"))
            for level in range(1, 7)
        },
        "link_count": len(soup.find_all("a", href=True)),
        "visible_text_character_count": len(body_text),
        "menu_related_text": relevant_text[:20],
        "menu_related_links": relevant_links[:20],
    }


def continue_from_remembered_login(page: Page) -> None:
    email_input = page.get_by_label("Email address", exact=True)
    next_button = page.get_by_role("button", name="Next", exact=True)
    if not email_input.is_visible() or not next_button.is_visible():
        raise RuntimeError(
            "The login page appeared, but its expected Email address or "
            "Next control was not found."
        )

    page.wait_for_timeout(EMAIL_AUTOFILL_WAIT_MS)
    has_remembered_email = email_input.evaluate(
        "element => element.value.trim().length > 0"
    )
    if not has_remembered_email:
        raise RuntimeError(
            "The email did not autofill after 3 seconds. Run "
            "initialize_browser.py, enter the school email once, and confirm "
            "Remember Me is selected. The scraper does not save the email."
        )

    remember_me = page.get_by_label("Remember me", exact=True)
    if remember_me.count() and not remember_me.is_checked():
        remember_me.check()

    print("Using the remembered email to continue with Next.")
    print(
        "If a password or MFA prompt appears, complete it manually "
        "in the browser."
    )
    next_button.click()


def get_working_page(context: BrowserContext) -> Page:
    for existing_page in context.pages:
        if existing_page.url in {"about:blank", "chrome://newtab/"}:
            existing_page.close()

    open_pages = [
        existing_page
        for existing_page in context.pages
        if not existing_page.is_closed()
    ]
    return open_pages[0] if open_pages else context.new_page()


def minimize_browser_window(context: BrowserContext, page: Page) -> None:
    session = context.new_cdp_session(page)
    try:
        window_id = session.send("Browser.getWindowForTarget")["windowId"]
        session.send(
            "Browser.setWindowBounds",
            {
                "windowId": window_id,
                "bounds": {"windowState": "minimized"},
            },
        )
        bounds = session.send(
            "Browser.getWindowBounds",
            {"windowId": window_id},
        )["bounds"]
        if bounds.get("windowState") != "minimized":
            raise RuntimeError(
                "Chromium did not minimize its window as requested."
            )
    finally:
        session.detach()


def main() -> None:
    if not PROFILE_DIR.is_dir():
        raise RuntimeError(
            "Browser profile not found. Run initialize_browser.py first "
            "and complete the manual sign-in."
        )

    with sync_playwright() as playwright:
        context = playwright.chromium.launch_persistent_context(
            user_data_dir=str(PROFILE_DIR),
            headless=False,
        )

        try:
            page = get_working_page(context)
            minimize_browser_window(context, page)
            print("Opening the Dining Room Menu page with the saved profile...")
            page.goto(DINING_MENU_URL, wait_until="domcontentloaded")

            try:
                page.wait_for_function(
                    LOGIN_OR_MENU_READY_JS,
                    timeout=LOGIN_STATE_TIMEOUT_MS,
                )
            except PlaywrightTimeoutError as error:
                current_location = safe_location(page.url)
                raise RuntimeError(
                    "Neither the login form nor the Dining Room Menu page appeared. "
                    f"Current page: {current_location}. "
                    "Check the browser page, then run initialize_browser.py "
                    "if needed."
                ) from error

            if not is_dining_menu_page(page.url):
                continue_from_remembered_login(page)

            try:
                page.wait_for_function(
                    MENU_READY_JS,
                    timeout=MENU_TIMEOUT_MS,
                )
            except PlaywrightTimeoutError as error:
                current_location = safe_location(page.url)
                raise RuntimeError(
                    "The Dining Room Menu page did not become ready. "
                    f"Current page: {current_location}. "
                    "Complete any visible MFA prompt, or run "
                    "initialize_browser.py to sign in again."
                ) from error

            if not is_dining_menu_page(page.url):
                raise RuntimeError(
                    "The browser did not remain on the Dining Room Menu page. "
                    f"Current page: {safe_location(page.url)}"
                )

            summary = summarize_html(
                page.content(),
                page.title(),
                safe_location(page.url),
            )
            if summary["visible_text_character_count"] == 0:
                raise RuntimeError(
                    "The Dining Room Menu page loaded without visible text; "
                    "refusing to treat an empty page as a successful parse."
                )
            print("Parsed page structure:")
            print(json.dumps(summary, indent=2))
        finally:
            context.close()


if __name__ == "__main__":
    main()
