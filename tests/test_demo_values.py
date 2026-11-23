import re

from app import demo_fixture



def numbers(page):
    """The demo score, radar points and bar percentages as rendered."""
    section = page[page.index('class="demo-section"'): page.index('class="card priorities-card"')]
    return {
        "radar": re.search(r'<polygon points="([^"]+)" class="radar-shape"', section).group(1),
        "bars": re.findall(r'class="bar-value">(\d+)%<', section),
    }


def test_fixture_values_are_fixed_and_valid():
    data = demo_fixture.load()
    assert data["score"] == 62
    assert [(a["name"], a["value"]) for a in data["axes"]] == [
        ("Life cover", 72), ("Hospitalisation", 65), ("Critical illness", 58),
        ("Disability", 35), ("Retirement", 48), ("Liability", 20),
    ]
    assert demo_fixture.load() is demo_fixture.load()


def test_breakdown_is_tailored_not_illustrative(browser):
    browser.signup()
    browser.onboard()
    page = browser.get("/dashboard").get_data(as_text=True)
    assert 'id="tailored-breakdown"' in page and "Your coverage map" in page
    assert "Illustrative" not in page and "Coverage breakdown (demo)" not in page and 'class="radar-shape"' not in page
    for key in ("life", "hospital", "critical_illness", "disability", "retirement", "liability"):
        assert f'id="dash-area-{key}"' in page


def test_the_map_follows_each_customers_own_answers(browser):
    browser.signup(email="a@example.com")
    browser.onboard()
    first = browser.get("/dashboard").get_data(as_text=True)
    browser.logout()
    browser.signup(email="b@example.com")
    browser.onboard({1: "46_plus", 2: "self_employed", 3: "no_one", 4: "under_100",
                     5: "hospital", 6: "before_60", 7: "public_b1", 8: "none"})
    second = browser.get("/dashboard").get_data(as_text=True)
    pick = lambda page: re.search(r'id="map-data">(.*?)</script>', page, re.S).group(1)
    assert pick(first) != pick(second)


def test_priorities_still_follow_answers(browser):
    browser.signup()
    browser.onboard()
    assert "Protecting the people who rely on your income" in browser.get("/dashboard").get_data(as_text=True)
