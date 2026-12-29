from datetime import datetime
from pathlib import Path
from queue import Empty, Queue
import re
from threading import Thread
from time import sleep
from urllib.parse import urlsplit

from playwright.sync_api import (
    BrowserContext,
    Error as PlaywrightError,
    Frame,
    Page,
    Request,
    Response,
    TimeoutError as PlaywrightTimeoutError,
    sync_playwright,
)


PROJECT_DIR = Path(__file__).resolve().parent
PROFILE_DIR = PROJECT_DIR / "browser" / "profile"
LOGIN_URL = "https://westtown.myschoolapp.com/app?svcid=edu#login"


def safe_url(url: str) -> str:
    parts = urlsplit(url)
    route = (
        f"#{parts.fragment}"
        if re.fullmatch(r"[A-Za-z0-9_/-]{1,100}", parts.fragment)
        else ""
    )
    return f"{parts.scheme}://{parts.netloc}{parts.path}{route}"


def log_event(event: str, url: str | None = None) -> None:
    timestamp = datetime.now().astimezone().isoformat(timespec="seconds")
    detail = f" | {safe_url(url)}" if url else ""
    print(f"[{timestamp}] {event}{detail}", flush=True)


def wait_for_enter(context: BrowserContext, prompt: str) -> None:
    input_result: Queue[bool] = Queue(maxsize=1)

    def read_input() -> None:
        try:
            input(prompt)
        except EOFError:
            input_result.put(False)
        else:
            input_result.put(True)

    Thread(target=read_input, daemon=True).start()

    while True:
        try:
            confirmed = input_result.get_nowait()
        except Empty:
            open_pages = [
                page for page in context.pages if not page.is_closed()
            ]
            if open_pages:
                page = open_pages[0]
                try:
                    page.wait_for_timeout(100)
                except PlaywrightError:
                    if not page.is_closed():
                        raise
            else:
                sleep(0.1)
        else:
            if not confirmed:
                raise EOFError("Terminal input closed before ENTER was pressed.")
            return


def log_open_pages(context: BrowserContext, checkpoint: str) -> None:
    open_pages = [page for page in context.pages if not page.is_closed()]
    if not open_pages:
        log_event(f"{checkpoint}: no open pages")
    for index, page in enumerate(open_pages, start=1):
        log_event(f"{checkpoint} page {index}", page.url)


def select_remember_me(page: Page) -> None:
    email_input = page.get_by_label("Email address", exact=True)
    try:
        email_input.wait_for(state="visible", timeout=5_000)
    except PlaywrightTimeoutError:
        print("No MyWesttown email form is visible; continue if already signed in.")
        return

    remember_me = page.get_by_label("Remember me", exact=True)
    if not remember_me.count():
        raise RuntimeError(
            "The email form is visible, but its Remember Me checkbox was not found."
        )
    if not remember_me.is_checked():
        remember_me.check()
    print("Remember Me is selected.")


def get_working_page(context: BrowserContext) -> Page:
    for page in context.pages:
        if page.url in {"about:blank", "chrome://newtab/"}:
            page.close()

    open_pages = [page for page in context.pages if not page.is_closed()]
    return open_pages[0] if open_pages else context.new_page()


def main() -> None:
    PROFILE_DIR.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as playwright:
        context = playwright.chromium.launch_persistent_context(
            user_data_dir=str(PROFILE_DIR),
            headless=False,
            accept_downloads=True,
        )

        try:
            page_number = 0

            def attach_page(page: Page) -> None:
                nonlocal page_number
                page_number += 1
                current_page_number = page_number
                log_event(f"page {current_page_number} opened", page.url)

                def log_navigation(frame: Frame) -> None:
                    frame_type = (
                        "main-frame"
                        if frame == page.main_frame
                        else "child-frame"
                    )
                    log_event(
                        f"page {current_page_number} {frame_type} navigation",
                        frame.url,
                    )

                def log_response(response: Response) -> None:
                    request = response.request
                    if request.is_navigation_request():
                        frame_type = (
                            "main-frame"
                            if request.frame == page.main_frame
                            else "child-frame"
                        )
                        log_event(
                            f"page {current_page_number} {frame_type} "
                            f"navigation response "
                            f"(HTTP {response.status})",
                            response.url,
                        )

                def log_request_failure(request: Request) -> None:
                    if request.is_navigation_request():
                        log_event(
                            f"page {current_page_number} navigation request failed",
                            request.url,
                        )

                def log_page_closed() -> None:
                    log_event(f"page {current_page_number} closed")

                def log_page_error(error: PlaywrightError) -> None:
                    log_event(
                        f"page {current_page_number} JavaScript error "
                        f"({type(error).__name__})"
                    )

                page.on("framenavigated", log_navigation)
                page.on("response", log_response)
                page.on("requestfailed", log_request_failure)
                page.on("close", log_page_closed)
                page.on("pageerror", log_page_error)

            def log_context_closed() -> None:
                log_event("browser context closed")

            context.on("page", attach_page)
            context.on("close", log_context_closed)
            for existing_page in context.pages:
                attach_page(existing_page)

            page = get_working_page(context)
            log_event("opening MyWesttown login page", LOGIN_URL)
            page.goto(LOGIN_URL, wait_until="domcontentloaded")

            log_event("initial navigation finished", page.url)
            select_remember_me(page)
            print(
                "First-time setup: enter your school email in the browser, "
                "then click Next."
            )
            print(
                "Complete any password or Google MFA prompt manually, "
                "and wait until the student page appears."
            )
            wait_for_enter(
                context,
                "Press ENTER after the student page is visible... ",
            )
            log_open_pages(context, "manual login checkpoint")

            wait_for_enter(context, "Press ENTER to close the browser... ")
            log_open_pages(context, "before browser close")
        finally:
            context.close()


if __name__ == "__main__":
    main()
