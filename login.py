"""Sign in to Snowology once, from a terminal, and save the session."""
import re
from pathlib import Path
from playwright.sync_api import sync_playwright

Path(".auth").mkdir(exist_ok=True)
with sync_playwright() as p:
    browser = p.chromium.launch()
    major = browser.version.split(".")[0]
    context = browser.new_context(user_agent=(
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        f"(KHTML, like Gecko) Chrome/{major}.0.0.0 Safari/537.36"))
    page = context.new_page()
    try:
        page.goto("https://snowology.com/app-welcome/")
        page.wait_for_timeout(5000)
        page.get_by_text("Sign In", exact=True).last.click()
        page.wait_for_timeout(5000)
        box = page.locator("input[type=email]:visible, input[placeholder*=mail i]:visible").first
        box.fill(input("Your Snowology email: ").strip())
        box.press("Enter")
        page.wait_for_timeout(5000)
        code = input("4-digit code from the email (don't tap the link): ").strip()
        page.locator("input:visible:not([type=email]):not([type=hidden])").first.click()
        page.keyboard.type(code, delay=150)
        page.keyboard.press("Enter")
        page.wait_for_timeout(8000)
        context.storage_state(path=".auth/state.json")
        page.screenshot(path=".auth/result.png", full_page=True)
        print("Saved .auth/state.json. Open .auth/result.png to check you're signed in.")
    except Exception as e:
        page.screenshot(path=".auth/error.png", full_page=True)
        print("Failed, see .auth/error.png:", e)
    browser.close()
