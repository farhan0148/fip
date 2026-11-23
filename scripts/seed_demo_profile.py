"""Give the demo client a finished profile so every page has data: answers, confirmed review, a saved
simulator scenario, an assigned FC and three demo meetings. Safe to re-run. Run: python scripts/seed_demo_profile.py"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import create_app  # noqa: E402

ANSWERS = {1: "31_45", 2: "full_time", 3: "spouse_child", 4: "100_300", 5: "family_income", 6: "at_65", 7: "private", 8: "personal_employer"}
SCENARIO = {"age": "35", "support_years": "10", "support_annual": "40,000", "housing_debt": "80,000", "other_debts": "10,000",
            "savings": "50,000", "existing_cover": "150,000"}

app = create_app()
c = app.test_client()
with c.session_transaction() as s:
    s["_csrf"] = "seed-token"


def post(url, **kw):
    kw.setdefault("data", {})["_csrf"] = "seed-token"
    return c.post(url, **kw)


assert post("/login", data={"email": "demo@example.com", "password": "demo-password-1"}).status_code in (200, 302)
for number, key in ANSWERS.items():
    post(f"/onboarding/question/{number}", data={"answer": key, "other_text": "", "action": "next"})
print("review", post("/onboarding/review").status_code)
r = c.post("/simulator/save", json={"fields": SCENARIO, "plans": [], "events": []}, headers={"X-CSRF-Token": "seed-token"})
print("scenario", r.status_code)
out = app.test_cli_runner().invoke(args=["seed-meetings"])
print(out.output.strip()[:400])

# coverage-chat facts, so the demo client's coverage map has covered, partial and gap areas
with app.app_context():
    from app import coverage_map as cm, services
    from app.models import User

    demo = User.query.filter_by(email="demo@example.com").one()
    for f, k in {"c_life": "enough", "c_hosp": "ip_rider", "c_ci": "some", "c_dis": "employer", "c_ret": "some", "c_liab": "no"}.items():
        services._upsert(demo, cm.get_field(f), "answered", [k], None)
    print("coverage facts saved")
