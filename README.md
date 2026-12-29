
# Westtown Dining Scraper

An automated tool for retrieving and parsing dining menus
from MyWesttown.

## Current Status

Phase 1: browser login and session testing. The `initialize_browser.py` script
opens a persistent Chromium profile for manual sign-in and selects Remember Me
when the email form is available. The `menu_scraper.py` script reuses that
profile, presses Next when a remembered email is present, opens the Dining Room
Menu resource board, and parses a structural summary plus menu-related links
with Beautiful Soup. It never hard-codes or logs credentials. Menu PDFs are not
yet downloaded or parsed.

## Graphical Interface

Start the desktop interface with:

```powershell
.\.venv\Scripts\python.exe .\gui.py
```

Use **Initialize browser** for the first manual sign-in, then **Open dining
menu** for later runs. Each task opens a separate console for its progress and
prompts; complete login or MFA in the browser and press Enter in that console
when requested. The menu browser starts minimized; restore it from the taskbar
if you need to complete a sign-in prompt. Only one task may use the saved
browser profile at a time.
The **Stop running task** button requests a graceful stop so the script can
close the browser context before the GUI exits.
Use **Open menu history folder** to browse saved files in `saves/`. Future
downloaded PDFs are kept out of Git.

Chromium may print `libpng warning: iCCP: known incorrect sRGB profile` for an
image whose embedded color profile is malformed; this is a non-fatal image
warning, not a login or scraping error.

On first use, initialize the browser and sign in manually:

```powershell
.\.venv\Scripts\python.exe .\initialize_browser.py
```

In the browser, enter the school email once, confirm Remember Me is selected,
click Next, and complete any password or MFA prompt manually. Wait for the
student page, then return to the terminal and press Enter to confirm; press
Enter again to close the browser. The program does not save the email or
password outside the browser profile.

On later runs, the menu script waits three seconds for MyWesttown to autofill
the remembered email, then clicks Next automatically:

```powershell
.\.venv\Scripts\python.exe .\menu_scraper.py
```

Complete any password or MFA prompt manually. The browser profile is stored in
`browser/profile/` and is excluded from Git.
Close the initializer before running the scraper; Chromium profiles cannot be
used by two browser processes at the same time.

## Planned Features

- Automated browser navigation
- Dining menu PDF detection
- Automatic PDF downloading
- Menu data extraction

## Technologies

- Python
- Playwright
- Beautiful Soup
- PyMuPDF
