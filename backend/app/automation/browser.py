from playwright.sync_api import Browser, Playwright, sync_playwright

from app.core.config import Settings


def launch_chromium(
    playwright: Playwright,
    settings: Settings,
) -> Browser:
    launch_options: dict[str, object] = {
        "headless": settings.automation_headless,
        "args": ["--disable-dev-shm-usage"],
    }
    if settings.automation_chromium_executable is not None:
        launch_options["executable_path"] = str(
            settings.automation_chromium_executable
        )
    return playwright.chromium.launch(**launch_options)


def start_playwright() -> Playwright:
    return sync_playwright().start()
