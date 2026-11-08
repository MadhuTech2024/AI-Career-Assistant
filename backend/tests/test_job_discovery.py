from app.automation.job_discovery import (
    JobBoard,
    JobSourceConfigurationError,
    configured_job_sources,
    fetch_source_jobs,
)
from app.automation.browser_manager import BrowserManager
from app.automation.browser_manager import BrowserAutomationError
from app.automation.job_extractors import (
    extract_fixture_jobs,
    extract_greenhouse_jobs,
    extract_lever_jobs,
)
from app.automation.job_normalizer import normalize_job
from app.core.config import Settings
import pytest
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError


def make_settings(**overrides) -> Settings:
    values = {
        "database_url": "sqlite+pysqlite:///:memory:",
        "jwt_secret": "test-only-signing-secret-not-for-production-123456",
        "automation_greenhouse_boards": "",
        "automation_lever_sites": "",
    }
    values.update(overrides)
    return Settings(**values)


@pytest.fixture
def browser_page():
    settings = make_settings()
    with BrowserManager(settings) as manager:
        page = manager.new_page()

        def load_fixture(html: str):
            page.set_content(html, wait_until="domcontentloaded")
            return page

        yield load_fixture
        page.close()


def test_browser_manager_starts_chromium_and_cleans_up() -> None:
    manager = BrowserManager(make_settings())
    with manager:
        page = manager.new_page()
        page.set_content("<title>Fixture</title><p>Ready</p>")
        assert page.title() == "Fixture"
        assert page.locator("p").inner_text() == "Ready"

    assert manager._browser is None
    assert manager._context is None
    assert manager._playwright is None


def test_browser_manager_enforces_page_limit() -> None:
    manager = BrowserManager(make_settings(automation_max_sources=1))
    with manager:
        manager.new_page()
        with pytest.raises(BrowserAutomationError) as error:
            manager.new_page()
    assert error.value.code == "page_limit_exceeded"


@pytest.mark.parametrize(
    ("page_error", "expected_code"),
    [
        (
            PlaywrightTimeoutError("navigation timed out"),
            "navigation_timeout",
        ),
    ],
)
def test_browser_manager_reports_navigation_timeouts(
    monkeypatch,
    page_error,
    expected_code: str,
) -> None:
    class FakePage:
        def goto(self, *_args, **_kwargs):
            raise page_error

        def close(self):
            pass

    manager = BrowserManager(make_settings())
    monkeypatch.setattr(
        "app.automation.browser_manager.validate_source_url",
        lambda value: value,
    )
    monkeypatch.setattr(manager, "new_page", lambda: FakePage())

    with pytest.raises(BrowserAutomationError) as error:
        manager.fetch_json("https://boards-api.greenhouse.io/v1/boards/a/jobs")

    assert error.value.code == expected_code


def test_browser_manager_detects_captcha_pages(monkeypatch) -> None:
    class FakeResponse:
        status = 200
        headers = {"content-type": "text/html"}

        def body(self):
            return b"<html>Verify you are human - captcha</html>"

    class FakePage:
        def goto(self, *_args, **_kwargs):
            return FakeResponse()

        def close(self):
            pass

    manager = BrowserManager(make_settings())
    monkeypatch.setattr(
        "app.automation.browser_manager.validate_source_url",
        lambda value: value,
    )
    monkeypatch.setattr(manager, "new_page", lambda: FakePage())

    with pytest.raises(BrowserAutomationError) as error:
        manager.fetch_json("https://api.lever.co/v0/postings/a?mode=json")

    assert error.value.code == "source_requires_manual_access"


def test_greenhouse_extractor_handles_missing_optional_fields() -> None:
    listings = extract_greenhouse_jobs(
        {
            "jobs": [
                {
                    "id": 42,
                    "title": "Python Developer",
                    "absolute_url": "https://boards.greenhouse.io/acme/jobs/42",
                    "content": "<p>Python and SQL.</p>",
                    "location": {"name": "Hyderabad"},
                }
            ]
        },
        company="Acme",
        board_name="acme",
    )

    job = normalize_job(listings[0])
    assert job is not None
    assert job.title == "Python Developer"
    assert job.company == "Acme"
    assert job.employment_type is None
    assert job.experience_level is None
    assert job.required_skills == []


def test_lever_extractor_uses_explicit_categories_and_requirements() -> None:
    listings = extract_lever_jobs(
        [
            {
                "id": "public-42",
                "text": "Python Engineer",
                "hostedUrl": "https://jobs.lever.co/acme/42",
                "descriptionPlain": "Develop APIs.",
                "categories": {
                    "location": "Remote",
                    "commitment": "Full-time",
                    "level": "Entry-level",
                },
                "lists": [
                    {"text": "Requirements", "content": ["Python", "SQL"]}
                ],
            }
        ],
        company="Acme",
        site_name="acme",
    )

    job = normalize_job(listings[0])
    assert job is not None
    assert job.location == "Remote"
    assert job.employment_type == "Full-time"
    assert job.experience_level == "Entry-level"
    assert job.required_skills == ["Python", "SQL"]


def test_source_configuration_parses_fixed_board_identifiers() -> None:
    settings = make_settings(
        automation_greenhouse_boards="acme=Acme Inc",
        automation_lever_sites="another=Another Inc",
    )

    sources = configured_job_sources(settings)

    assert [(source.provider, source.board_name) for source in sources] == [
        ("greenhouse", "acme"),
        ("lever", "another"),
    ]


def test_source_configuration_rejects_url_like_values() -> None:
    settings = make_settings(
        automation_greenhouse_boards="https://example.com=Example"
    )

    try:
        configured_job_sources(settings)
    except JobSourceConfigurationError:
        pass
    else:
        raise AssertionError("URL-like board identifiers must be rejected.")


def test_source_adapter_requests_only_fixed_official_api_urls() -> None:
    calls = []

    class FakeBrowserManager:
        def fetch_json(self, url):
            calls.append(url)
            return {"jobs": []}

    fetch_source_jobs(
        FakeBrowserManager(),
        JobBoard("acme", "Acme Inc", "greenhouse"),
        max_results=10,
    )

    assert calls == [
        "https://boards-api.greenhouse.io/v1/boards/acme/jobs?content=true"
    ]


def test_fixture_extractor_reads_stable_data_attributes(browser_page) -> None:
    page = browser_page(
        """
        <article data-job-card data-job-id="fixture-1">
          <h2 data-job-title>Python Developer</h2>
          <span data-job-company>Example Labs</span>
          <span data-job-location>Hyderabad</span>
          <div data-job-description>Python and SQL.</div>
          <a data-job-url href="https://jobs.lever.co/example/fixture-1">Open</a>
        </article>
        """
    )

    jobs = extract_fixture_jobs(page)

    assert len(jobs) == 1
    normalized = normalize_job(jobs[0])
    assert normalized is not None
    assert normalized.title == "Python Developer"
    assert normalized.company == "Example Labs"
    assert normalized.location == "Hyderabad"
