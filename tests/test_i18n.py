"""Interface language: the Settings language changes the client app, plan summaries default to it, and names and
quoted wording stay as they are. Logged-out pages and the FC portal stay in English."""

import json
import re

import pytest

from app import i18n
from app.models import User


@pytest.fixture()
def client_user(browser, seeded):
    browser.signup(name="Mei Lin", email="mei@example.com")
    browser.onboard()
    return browser


def _set_language(browser, code):
    r = browser.post("/settings", {"text_size": "normal", "language": code})
    assert r.status_code == 302
    return r


def test_every_used_string_has_all_three_translations(app):
    i18n.load()
    for code in ("zh", "ms", "ta"):
        assert i18n.missing(code) == [], code


def test_translations_keep_every_placeholder(app):
    raw = json.loads(i18n._STRINGS_FILE.read_text(encoding="utf-8"))
    placeholder = re.compile(r"\{(\w+)\}")
    for english, by_lang in raw.items():
        for code, text in by_lang.items():
            assert set(placeholder.findall(text)) == set(placeholder.findall(english)), (code, english)


def test_missing_or_broken_translation_falls_back_to_english(app):
    assert i18n.translate("Some text nobody translated", "zh") == "Some text nobody translated"
    assert i18n.translate("Welcome, {name}", "zh", name="Mei") == "欢迎，Mei"
    i18n._catalog["zh"]["Broken {x}"] = "坏的 {y}"
    try:
        assert i18n.translate("Broken {x}", "zh", x="1") == "Broken 1"
    finally:
        del i18n._catalog["zh"]["Broken {x}"]


def test_settings_language_changes_the_whole_client_app(client_user):
    page = client_user.get("/settings").get_data(as_text=True)
    assert 'id="language"' in page and "Bahasa Melayu" in page and 'lang="en"' in page
    _set_language(client_user, "zh")
    assert User.query.filter_by(email="mei@example.com").one().language == "zh"

    settings = client_user.get("/settings?saved=1").get_data(as_text=True)
    assert '<html lang="zh-Hans" data-ui-lang="zh">' in settings
    assert "已保存。" in settings and "设置" in settings and 'value="zh" selected' in settings

    dashboard = client_user.get("/dashboard").get_data(as_text=True)
    assert "计划" in dashboard and "登出" in dashboard and "Log out" not in dashboard
    assert "PRU" in dashboard                     # product names are never translated
    # the coverage map JSON the page draws from is in the reader's language
    cmap = json.loads(re.search(r'id="map-data">(.*?)</script>', dashboard, re.S).group(1))
    assert {"人寿", "住院", "退休"} <= {a["label"] for a in cmap["areas"]}
    # the scripts get the translations they use, and only those
    strings = json.loads(re.search(r"data-i18n='(.*?)'", dashboard, re.S).group(1))   # data, not an inline script
    assert strings["Looks good"] == "看起来不错" and "Log out" not in strings


def test_plan_summary_defaults_to_the_saved_language_and_a_tab_overrides_it(client_user):
    from app.catalogue import legacy_demo_policies

    plan = legacy_demo_policies()[0]
    _set_language(client_user, "ta")
    page = client_user.get(f"/plans/{plan.id}").get_data(as_text=True)
    assert re.search(r'class="lang-tab is-active"[^>]*>தமிழ்', page)
    assert "திட்டச் சுருக்கம்" in page and plan.name in page            # heading in Tamil, plan name unchanged
    english_tab = client_user.get(f"/plans/{plan.id}?lang=en").get_data(as_text=True)
    assert re.search(r'class="lang-tab is-active"[^>]*>EN', english_tab)
    assert "திட்டச் சுருக்கம்" in english_tab                         # the interface stays in the saved language
    # the English tab is a POST form that generates on toggle, so English stays reachable
    assert re.search(r'<button type="submit" class="lang-tab" lang="en">EN</button>', page)
    assert 'value="ta" selected' in client_user.get("/ask").get_data(as_text=True)


def test_logged_out_pages_and_the_fc_portal_stay_in_english(client_user, app):
    _set_language(client_user, "ms")
    client_user.logout()
    login = client_user.get("/login").get_data(as_text=True)
    assert '<html lang="en"' in login
    fc = User.query.filter_by(role="fc").first()
    fc.language = "zh"                                 # even an FC with another saved language
    from app.extensions import db
    db.session.commit()
    client_user.login(email=fc.email, password="demo-fc-password-1")
    portal = client_user.get("/fc").get_data(as_text=True)
    assert '<html lang="en"' in portal and "Log out" in portal


def test_clear_my_data_returns_the_interface_to_english(client_user):
    _set_language(client_user, "ms")
    assert "Tetapan" in client_user.get("/settings").get_data(as_text=True)
    client_user.post("/settings/clear")
    page = client_user.get("/settings").get_data(as_text=True)
    assert '<html lang="en"' in page and "Settings" in page


def test_dates_follow_the_interface_language(app):
    from datetime import datetime

    when = datetime(2026, 4, 5, 14, 30)
    with app.test_request_context():
        assert i18n.format_date(when) == "05 Apr 2026"
        assert i18n.format_date(when, long=True) == "5 April 2026"
    for code, expected in (("zh", "2026年4月5日"), ("ms", "5 April 2026"), ("ta", "5 ஏப்ரல் 2026")):
        with app.test_request_context():
            from flask import g
            g.user = User(full_name="x", email="x@example.com", password_hash="x", role="client", language=code)
            assert i18n.format_date(when) == expected


def test_simulator_explanation_is_translated_only_when_every_figure_survives(app):
    from app.ai import explain

    result = {"gap_today": 130000, "gap_after_events": 230000, "final_gap": 80000,
              "contributions": [{"label": "New child", "input_label": "Support need", "gap_effect": 100000},
                                {"label": "PRUActive Term", "input_label": "Death cover", "gap_effect": -150000}]}
    english = json.dumps({"summary": "Your gap rises from S$130,000 to S$230,000 after the new child, "
                                     "then falls to S$80,000 with the plan."})

    def good(system, message):
        if system.startswith("Translate"):
            return json.dumps({"summary": "您的缺口从 S$130,000 增加到 S$230,000，然后降至 S$80,000。"})
        return english

    def drops_a_figure(system, message):
        if system.startswith("Translate"):
            return json.dumps({"summary": "您的缺口增加到 S$230,000。"})
        return english

    with app.test_request_context():
        from flask import g
        g.user = User(full_name="x", email="x@example.com", password_hash="x", role="client", language="zh")
        ok = explain.explain(result, complete=good, language="zh")
        assert ok["source"] == "ai" and ok["summary"].startswith("您的缺口") and ok["label"] == "AI 生成的说明，数字来自模拟器计算"
        fallback = explain.explain(result, complete=drops_a_figure, language="zh")
        assert fallback["source"] == "standard" and fallback["reason"] == "invalid_output"
        assert "S$130,000" in fallback["summary"] and "S$80,000" in fallback["summary"] and "缺口" in fallback["summary"]
