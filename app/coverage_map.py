"""The coverage map: where the customer stands in six areas, from their own answers.

Nothing here is a number the customer has to interpret. Each area ends up as one of four states:
covered ("Looks good"), partial ("Partly covered"), gap ("Gap to cover") or unknown ("Not sure yet"), with a plain
sentence saying why and what to do next. The state changes as soon as an answer changes. Unknown stays unknown:
we never guess a state for something the customer has not told us.
"""

from .i18n import _
from .questions import QUESTIONS, Option, Question, get_question_by_id


def _field(id_, title, review_label, options):
    return Question(id=id_, number=0, title=title, why="", review_label=review_label, summary_label=review_label,
                    options=tuple(Option(k, l) for k, l in options))


# What the customer has today, one question per area. Stored like the other answers (QuestionnaireAnswer).
EXTRA = {q.id: q for q in (
    _field("c_life", "Would your life cover be enough?", "Is your life cover enough", [
        ("enough", "Yes, it would be enough"), ("not_enough", "No, probably not enough")]),
    _field("c_hosp", "What hospital cover do you have?", "Hospital cover", [
        ("ip_rider", "Integrated Shield Plan with a rider"), ("ip", "Integrated Shield Plan, no rider"),
        ("employer", "Through my employer"), ("basic", "MediShield Life only"), ("none", "None")]),
    _field("c_ci", "Critical illness cover", "Critical illness cover", [
        ("enough", "Yes, and I think it is enough"), ("some", "Yes, but probably not enough"), ("none", "No")]),
    _field("c_dis", "If you could not work for a year", "If you could not work", [
        ("insured", "Disability or income cover"), ("employer", "My employer's benefits"),
        ("savings", "My savings or family"), ("nothing", "I would struggle")]),
    _field("c_ret", "Retirement preparation", "Retirement preparation", [
        ("on_track", "On track (CPF plus savings or a plan)"), ("some", "Some, mostly CPF"), ("none", "Not started")]),
    _field("c_liab", "Cover if someone claims against you", "Liability cover", [
        ("yes", "Yes, personal liability cover"), ("partly", "Only through car or home insurance"), ("no", "No")]),
)}

CORE = {q.id: q for q in QUESTIONS}


def get_field(field):
    return CORE.get(field) or EXTRA.get(field)


def option_label(field, key):
    q = get_field(field)
    return next((o.label for o in q.options if o.key == key), None) if q else None


UNSURE = "__unsure__"
STATUS_TAG = {"covered": "Looks good", "partial": "Partly covered", "gap": "Gap to cover", "unknown": "Not sure yet"}
RADAR_VALUE = {"covered": 100, "partial": 60, "gap": 20, "unknown": 0}   # drawing only, never shown as a number
AREAS = (("life", "Life"), ("hospital", "Hospital"), ("critical_illness", "Critical illness"),
         ("disability", "Disability"), ("retirement", "Retirement"), ("liability", "Liability"))
TODO = {
    "life": "Ask your Financial Consultant (FC) how much life cover your family would need.",
    "hospital": "Ask your FC what a rider would cost and what your plan leaves you to pay.",
    "critical_illness": "Ask your FC about a lump sum that pays if you are diagnosed with a serious illness.",
    "disability": "Ask your FC about income protection, so bills are paid if you cannot work.",
    "retirement": "Ask your FC to work out what you will need at retirement and how to get there.",
    "liability": "Ask your FC about personal liability cover. It is often cheap.",
}
RANK = {"high": 0, "normal": 1, "low": 2}


def facts_from_answers(answers):
    """(facts, unsure): facts maps a field to its chosen key, unsure is the set of fields the customer is not sure about."""
    facts, unsure = {}, set()
    for field, row in answers.items():
        if get_field(field) is None:
            continue
        if row.status == "skipped":
            unsure.add(field)
        elif row.selected and row.selected[0] != "other":
            facts[field] = row.selected[0]
    return facts, unsure


def _area(key, status, importance, headline, why):
    label = dict(AREAS)[key]
    tag = STATUS_TAG[status]
    if status == "gap" and importance == "low":
        tag = "Gap, lower priority"
    return {"key": key, "label": label, "status": status, "tag": tag, "importance": importance,
            "headline": headline, "why": why, "next": TODO[key] if status in ("partial", "gap") else
            ("Nothing to do now. Look at it again when your life changes." if status == "covered" else "Tell us a bit more and this fills in."),
            "value": RADAR_VALUE[status]}


def assess(facts, unsure=frozenset()):
    """Six areas, each with a state, a reason and a next step."""
    f = facts
    dependants = f.get("q3")
    has_dependants = dependants in ("spouse_child", "parents_family")
    age = f.get("q1")
    older = age in ("31_45", "46_plus")
    work = f.get("q2")
    out = []

    # Life cover
    life_importance = "high" if has_dependants else ("low" if dependants == "no_one" else "normal")
    q8 = f.get("q8")
    if q8 is None:
        out.append(_area("life", "unknown", life_importance, "We do not know your life cover yet.", "Tell us what you have today."))
    elif q8 == "none":
        why = ("Your family would have no payout to rely on if your income stopped." if has_dependants else
               "With no one depending on you this matters less today. Debts or a growing family would change that.")
        out.append(_area("life", "gap", life_importance, "You have no life cover.", why))
    elif q8 == "employer_only":
        out.append(_area("life", "partial", life_importance, "Your life cover comes only from work.",
                         "It usually ends when you leave or change jobs, and the amount is often modest."))
    else:
        verdict = f.get("c_life")
        if verdict == "not_enough":
            out.append(_area("life", "partial", life_importance, "You have personal life cover, but you feel it falls short.",
                             "The amount is the gap. Your family would need more than it pays."))
        elif verdict == "enough" or not has_dependants:
            out.append(_area("life", "covered", life_importance, "You have personal life cover.",
                             "You told us it is enough." if verdict == "enough" else "That fits your situation today."))
        else:
            out.append(_area("life", "partial", life_importance, "You have personal life cover, but we have not checked the amount.",
                             "Whether it is enough for your family is still open."))

    # Hospital
    hosp_importance = "high" if f.get("q5") == "hospital" else "normal"
    hosp, ward = f.get("c_hosp"), f.get("q7")
    if hosp is None:
        out.append(_area("hospital", "unknown", hosp_importance, "We do not know your hospital cover yet.", "Tell us what plan you have."))
    elif hosp == "ip_rider":
        out.append(_area("hospital", "covered", hosp_importance, "You have a private hospital plan with a rider.",
                         "A rider covers most of what the plan would leave you to pay."))
    elif hosp == "ip":
        out.append(_area("hospital", "partial", hosp_importance, "You have an Integrated Shield Plan without a rider.",
                         "You would still pay a share of every bill (co-payment and deductible)."))
    elif hosp == "employer":
        out.append(_area("hospital", "partial", hosp_importance, "Your hospital cover comes from work.",
                         "It usually stops when you leave the job, and may not cover your whole family."))
    elif hosp == "basic":
        if ward in ("private", "public_a"):
            out.append(_area("hospital", "gap", hosp_importance, "MediShield Life only covers basic wards.",
                             "You said you would prefer a private or A-ward stay, which it does not cover."))
        else:
            out.append(_area("hospital", "partial", hosp_importance, "You have MediShield Life only.",
                             "That covers basic ward care. A better ward or private hospital would be out of pocket."))
    else:
        out.append(_area("hospital", "gap", hosp_importance, "You have no hospital cover beyond the basics.",
                         "A long stay could be a large bill you pay yourself."))

    # Critical illness
    ci_importance = "high" if (has_dependants or older) else "normal"
    ci = f.get("c_ci")
    if ci is None:
        out.append(_area("critical_illness", "unknown", ci_importance, "We do not know your critical illness cover yet.", "Tell us whether you have any."))
    elif ci == "enough":
        out.append(_area("critical_illness", "covered", ci_importance, "You have critical illness cover.", "You told us it is enough."))
    elif ci == "some":
        out.append(_area("critical_illness", "partial", ci_importance, "You have some critical illness cover, but not enough.",
                         "A serious illness can mean a year or more without income as well as treatment costs."))
    else:
        out.append(_area("critical_illness", "gap", ci_importance, "You have no critical illness cover.",
                         "A serious illness would hit your savings and your income at the same time."))

    # Disability and income
    dis_importance = "low" if work == "not_working" else ("high" if work == "self_employed" or has_dependants else "normal")
    dis = f.get("c_dis")
    if dis is None:
        out.append(_area("disability", "unknown", dis_importance, "We do not know how your bills would be paid if you could not work.", "Tell us what you would rely on."))
    elif dis == "insured":
        out.append(_area("disability", "covered", dis_importance, "You have disability or income cover.", "Your bills would still be paid if you could not work."))
    elif dis == "employer":
        out.append(_area("disability", "partial", dis_importance, "You would rely on your employer's benefits.",
                         "Those are usually short-term and stop if you leave or the illness is long."))
    elif dis == "savings":
        out.append(_area("disability", "partial", dis_importance, "You would rely on savings or family.",
                         "That works for a few months. A long illness could use it all up."))
    else:
        out.append(_area("disability", "gap", dis_importance, "You would struggle if you could not work.",
                         "There is nothing in place to pay your bills while you recover."))

    # Retirement
    ret_importance = "high" if (age == "46_plus" or f.get("q5") == "retirement") else "normal"
    ret = f.get("c_ret")
    if ret is None:
        out.append(_area("retirement", "unknown", ret_importance, "We do not know how you are preparing for retirement.", "Tell us where you are."))
    elif ret == "on_track":
        out.append(_area("retirement", "covered", ret_importance, "You are on track for retirement.", "CPF plus your own savings or plan is a solid base."))
    elif ret == "some":
        out.append(_area("retirement", "partial", ret_importance, "You have started, mostly through CPF.",
                         "CPF alone rarely covers the lifestyle most people want."))
    else:
        out.append(_area("retirement", "gap", ret_importance, "You have not started planning for retirement.",
                         "The earlier you start, the less you need to set aside each month."))

    # Liability
    liab = f.get("c_liab")
    if liab is None:
        out.append(_area("liability", "unknown", "normal", "We do not know your liability cover yet.", "Tell us if you have any."))
    elif liab == "yes":
        out.append(_area("liability", "covered", "normal", "You have personal liability cover.", "A claim against you would be handled."))
    elif liab == "partly":
        out.append(_area("liability", "partial", "normal", "You are covered only through car or home insurance.",
                         "Claims outside the car or the home would not be covered."))
    else:
        out.append(_area("liability", "gap", "normal", "You have no liability cover.",
                         "If someone claimed you caused them injury or damage, you would pay yourself."))

    for item in out:
        item["unsure"] = _unsure_for(item["key"], unsure)
        if item["unsure"] and item["status"] == "unknown":
            item["why"] = "You were not sure. Your FC can help you find out."
    return out


_AREA_FIELD = {"life": "q8", "hospital": "c_hosp", "critical_illness": "c_ci", "disability": "c_dis",
               "retirement": "c_ret", "liability": "c_liab"}


def _unsure_for(area, unsure):
    return _AREA_FIELD[area] in unsure


def summarise(areas):
    """Built from areas that are already in the reader's language (see build)."""
    good = [a["label"] for a in areas if a["status"] == "covered"]
    partial = [a["label"] for a in areas if a["status"] == "partial"]
    gaps = [a["label"] for a in areas if a["status"] == "gap"]
    unknown = [a["label"] for a in areas if a["status"] == "unknown"]
    ranked = sorted((a for a in areas if a["status"] in ("gap", "partial")),
                    key=lambda a: (a["status"] != "gap", RANK[a["importance"]]))
    start = ranked[0] if ranked else None
    if start:
        sentence = (_("Start with {area}.", area=start["label"].lower()) + " " + start["headline"] + " "
                    + start["why"]).strip()
    elif unknown and len(unknown) == len(areas):
        sentence = _("Answer a few questions and your map fills in.")
    elif unknown:
        sentence = _("No gaps found in what you told us. {areas} still need an answer.", areas=", ".join(unknown))
    else:
        sentence = _("Everything you told us looks covered. Keep it up to date as life changes.")
    return {"good": good, "partial": partial, "gaps": gaps, "unknown": unknown,
            "start_with": start["key"] if start else None, "sentence": sentence}


def _translated(area):
    """The area's words in the reader's language. Keys and states stay as they are."""
    return {**area, **{k: _(area[k]) for k in ("label", "tag", "headline", "why", "next")}}


def build(answers):
    """The whole map from a {question_id: QuestionnaireAnswer} dict."""
    facts, unsure = facts_from_answers(answers)
    areas = [_translated(a) for a in assess(facts, unsure)]
    return {"areas": areas, "summary": summarise(areas)}
