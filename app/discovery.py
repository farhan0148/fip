"""The coverage conversation. Picks the next question, stores answers, and reads typed replies.

Answers are saved in QuestionnaireAnswer, the same place the old questionnaire used, so the dashboard, priorities and
the FC views keep working. The chat only adds the order of questions and the transcript.
Only a typed reply may ever reach the AI (see discovery_routes). Taps and edits are handled here with no AI call.
"""

import re

from . import coverage_map as cm, services
from .extensions import db
from .i18n import _
from .models import DiscoveryChat
from .questions import QUESTIONS

UNSURE = cm.UNSURE
MAX_TURNS = 80

# Topics in the order they are asked. A topic is skipped when it is already answered or does not apply.
ORDER = ("q1", "q2", "q3", "q8", "c_life", "c_hosp", "c_ci", "c_dis", "c_ret", "c_liab", "q7", "q6", "q4", "q5")

CHAT = {
    "q1": "How old are you? Type your age, or tap a range.",
    "q2": "Are you working at the moment?",
    "q3": "Does anyone depend on your income?",
    "q8": "What life insurance do you have today?",
    "c_life": "Would that life cover be enough to keep your family going for several years?",
    "c_hosp": "What do you have for hospital bills?",
    "c_ci": "Do you have cover that pays out if you are diagnosed with a serious illness, like cancer or a heart attack?",
    "c_dis": "If illness or injury stopped you working for a year, how would your bills get paid?",
    "c_ret": "How are you preparing for retirement?",
    "c_liab": "If someone said you caused them injury or damage, would you be covered?",
    "q7": "If you were in hospital, which ward would you want?",
    "q6": "When would you like to retire?",
    "q4": "What monthly budget would feel comfortable for insurance?",
    "q5": "Last one: what matters most to sort out first?",
}
ACKS = ("Got it.", "Thanks.", "Okay.", "Noted.", "Thanks, that helps.")


LABEL_OVERRIDE = {"q8": "Life cover", "q1": "Age", "c_life": "Life cover enough"}


def _label(field):
    return LABEL_OVERRIDE.get(field) or cm.get_field(field).review_label


# ---------- state ----------

def state_row(user):
    row = DiscoveryChat.query.filter_by(user_id=user.id).first()
    if row is None:
        row = DiscoveryChat(user_id=user.id, turns=[], current={}, pending=None, finished=False)
        db.session.add(row)
        db.session.flush()
    return row


def started(user):
    row = DiscoveryChat.query.filter_by(user_id=user.id).first()
    return row is not None and bool(row.turns)


def facts(user):
    return cm.facts_from_answers(services.answers_by_question(user))


def applies(field, f):
    if field == "c_life":
        return f.get("q8") in ("personal_only", "personal_employer") and f.get("q3") in ("spouse_child", "parents_family", "partner_only")
    if field == "q7":
        return f.get("c_hosp") in ("ip", "employer", "basic", "none")
    if field == "q6":
        return f.get("c_ret") in ("some", "none")
    return True


def candidates(user):
    f, _unsure = facts(user)
    recorded = set(services.answers_by_question(user))
    return [x for x in ORDER if x not in recorded and applies(x, f)]


def set_value(user, field, key):
    if key == UNSURE:
        return set_unsure(user, field)
    services._upsert(user, cm.get_field(field), "answered", [key], None)


def set_unsure(user, field):
    services._upsert(user, cm.get_field(field), "skipped", [], None)


def valid_value(field, key):
    return key == UNSURE or any(o.key == key for o in cm.get_field(field).options)


def band_for_age(age):
    if age < 30:
        return "under_30"
    if age == 30:
        return "30"
    return "31_45" if age <= 45 else "46_plus"


def add_turns(row, *turns):
    row.turns = (list(row.turns or []) + list(turns))[-MAX_TURNS:]


def question_payload(field, text=None):
    q = cm.get_field(field)
    return {"field": field, "kind": "choice", "text": text or _(CHAT[field]),
            "chips": [{"value": o.key, "label": _(o.label)} for o in q.options], "label": _(q.review_label)}


def advance(user, row, preferred=None, ack=None):
    """Ask the next question, or finish. Never calls the AI."""
    editing = bool((row.current or {}).get("edit"))
    cands = candidates(user)
    if editing or not cands:
        _finish(user, row, _("Updated. Your map has changed.") if editing else None)
        return
    field = preferred if preferred in cands else cands[0]
    ack = ack or _(ACKS[(len(row.turns or []) // 2) % len(ACKS)])
    payload = question_payload(field)
    row.current, row.finished = payload, False
    add_turns(row, {"who": "ai", "text": f"{ack} {payload['text']}"})
    db.session.commit()


def _finish(user, row, text=None):
    # Anything the old questionnaire expects but we never asked counts as "not sure", so the rest of the app is consistent.
    answers = services.answers_by_question(user)
    for q in QUESTIONS:
        if q.id not in answers:
            services.save_skip(user, q)
    row.finished, row.pending = True, None
    row.current = {"kind": "done"}
    add_turns(row, {"who": "ai", "text": text or _("That is what I needed. Your coverage map is on the right. Tap Change on anything to update it, and the map updates with you.")})
    db.session.commit()


def start(user):
    row = state_row(user)
    if not row.turns:
        name = (user.full_name or "").split(" ")[0] or _("there")
        add_turns(row, {"who": "ai", "text": _("Hi {name}. I'll ask a few quick things about the cover you have today, so we can show where you are well covered and where there are gaps. Tap an answer or type it your own way.", name=name)})
        cands = candidates(user)
        if cands:
            payload = question_payload(cands[0])
            row.current = payload
            add_turns(row, {"who": "ai", "text": payload["text"]})
        else:
            _finish(user, row)
        db.session.commit()
    return row


def begin_edit(user, row, field):
    payload = question_payload(field, _("Let's update this.") + " " + _(CHAT[field]))
    payload["edit"] = True
    row.current, row.finished, row.pending = payload, False, None
    add_turns(row, {"who": "ai", "text": payload["text"]})
    db.session.commit()


def pending_text(updates, ack=None):
    parts = []
    for u in updates:
        value = _("Not sure") if u["value"] == UNSURE else _(cm.option_label(u["field"], u["value"]))
        parts.append(f"{_(_label(u['field']))}: {value}")
    lead = (ack + " ") if ack else ""
    return lead + _("I understood: {answers}. Is that right?", answers="; ".join(parts))


def confirm_payload(updates, ack=None):
    return {"kind": "confirm", "text": pending_text(updates, ack),
            "chips": [{"value": "yes", "label": _("Yes, that's right")}, {"value": "no", "label": _("No")}]}


# ---------- what the screen shows ----------

def profile_view(user):
    answers = services.answers_by_question(user)
    f, unsure = cm.facts_from_answers(answers)
    confirmed = [{"field": x, "label": _(_label(x)), "value": _(cm.option_label(x, f[x]))} for x in ORDER if x in f]
    unknown = [{"field": x, "label": _(_label(x))} for x in ORDER if x in unsure]
    return {"confirmed": confirmed, "unknown": unknown, "left": len(candidates(user))}


def snapshot(user):
    row = state_row(user)
    answers = services.answers_by_question(user)
    pending = [{"label": _(_label(u["field"])), "value": _("Not sure") if u["value"] == UNSURE else _(cm.option_label(u["field"], u["value"]))}
               for u in (row.pending or {}).get("updates", [])]
    profile = profile_view(user)
    profile["estimates"] = pending
    return {"turns": row.turns or [], "current": row.current or {}, "finished": bool(row.finished),
            "profile": profile, "map": cm.build(answers)}


# ---------- the local reader (used when the AI is not set up, fails, or says something invalid) ----------

UNSURE_RE = re.compile(r"\b(not sure|unsure|idk|dunno|i don'?t know|do not know|no clue|not certain)\b")
NONE_RE = re.compile(r"\b(no|none|nothing|nope|nil|nah|don'?t have any|dont have any|do not have any)\b")
NONE_KEY = {"q8": "none", "c_hosp": "none", "c_ci": "none", "c_dis": "nothing", "c_ret": "none", "c_liab": "no", "q3": "no_one"}

KEYWORDS = {
    "q2": [("self_employed", r"self[- ]?employed|freelanc|own business|gig"), ("part_time", r"part[- ]?time"),
           ("not_working", r"not working|unemployed|student|retired|between jobs|no job|stay.?at.?home"),
           ("full_time", r"full[- ]?time|employed|office|\bi work\b|working")],
    "q3": [("spouse_child", r"wife|husband|spouse|\bkids?\b|child|children|\bson\b|daughter|baby"),
           ("parents_family", r"parents?|\bmum\b|\bmom\b|\bdad\b|mother|father|family|sibling"),
           ("partner_only", r"partner|girlfriend|boyfriend|fianc"), ("no_one", r"no ?one|nobody|just me|only me|myself|single")],
    "q8": [("personal_employer", r"both|(personal|own|private).{0,25}(and|plus|\+).{0,25}(work|employer|company)"),
           ("employer_only", r"employer|company|through work|from work|group|office"),
           ("personal_only", r"personal|own policy|term|whole life|private")],
    "c_life": [("not_enough", r"not enough|too little|not sufficient|\bshort\b|\blow\b|probably not|\bno\b"), ("enough", r"enough|sufficient|plenty|adequate|yes")],
    "c_hosp": [("ip_rider", r"rider|co-?pay|full cover"), ("ip", r"integrated|\bshield\b|\bip\b|private plan|prushield|great eastern|aia"),
               ("employer", r"employer|company|\bwork\b|office|group"), ("basic", r"medishield|basic|government|cpf")],
    "c_ci": [("some", r"some|a bit|little|small|not enough|but|probably not"), ("enough", r"enough|covered|plenty|yes")],
    "c_dis": [("nothing", r"nothing|no idea|struggle|no way"), ("insured", r"disability|income protection|insured|policy|tpd|covered"),
              ("employer", r"employer|company|boss|\bhr\b|benefits|\bmc\b"), ("savings", r"saving|cash|fund|parents|family|spouse|partner|wife|husband")],
    "c_ret": [("none", r"haven'?t|havent|not started|never|no plan|zero"), ("on_track", r"on track|plenty|annuity|invest|comfortable|enough|well"),
              ("some", r"some|cpf|a little|bit|starting|started")],
    "c_liab": [("partly", r"car|motor|home|house|travel|only|partly|some"), ("yes", r"yes|personal liability|covered|have")],
    "q7": [("private", r"private"), ("public_b1", r"\bb1\b"), ("public_a", r"a-ward|a ward|class a|public a"),
           ("no_preference", r"any|don'?t mind|no preference|whatever|not fussy|doesn'?t matter")],
    "q5": [("hospital", r"hospital|medical|bills|ward|surgery|illness"), ("retirement", r"retire|old age|later|cpf"),
           ("family_income", r"family|income|dependants?|loved ones|spouse|kids?")],
}


def parse_number(text):
    m = re.search(r"\d[\d,]*", text or "")
    return int(m.group(0).replace(",", "")) if m else None


def parse_age(text):
    n = parse_number(text)
    return n if n is not None and 13 <= n <= 100 else None


def local_interpret(field, text):
    """[{field, value}] for the asked field only. Same text, same result. Empty when nothing is clear."""
    t = " ".join((text or "").lower().replace("’", "'").split())
    if not t:
        return []
    if field == "q1":
        age = parse_age(t)
        return [{"field": "q1", "value": band_for_age(age)}] if age else []
    if field == "q4":
        n = parse_number(t)
        if n is None or n <= 0:
            return [{"field": "q4", "value": UNSURE}] if UNSURE_RE.search(t) else []
        return [{"field": "q4", "value": "under_100" if n < 100 else ("100_300" if n <= 300 else "300_500")}] if n <= 500 else []
    if field == "q6":
        n = parse_number(t)
        if n is not None and 40 <= n <= 80:
            return [{"field": "q6", "value": "before_60" if n < 60 else ("at_60" if n < 65 else "at_65")}]
    if UNSURE_RE.search(t) and not any(re.search(p, t) for _key, p in KEYWORDS.get(field, [])):
        return [{"field": field, "value": UNSURE}]
    if field in NONE_KEY and NONE_RE.search(t) and not re.search(r"not enough|no idea", t):
        return [{"field": field, "value": NONE_KEY[field]}]
    for key, pattern in KEYWORDS.get(field, []):
        if re.search(pattern, t):
            return [{"field": field, "value": key}]
    return []
