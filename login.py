"""Sign in to Snowology by hand once and save the session."""
from pathlib import Path
from playwright.sync_api import sync_playwright

Path(".auth").mkdir(exist_ok=True)
with sync_playwright() as p:
    browser = p.chromium.launch(headless=False)
    context = browser.new_context()
    context.new_page().goto("https://snowology.com/app-welcome/")
    input("Sign in with the emailed code (type it, don't open the link "
          "in another browser), then press Enter here...")
    context.storage_state(path=".auth/state.json")
    browser.close()
print("Saved .auth/state.json")
