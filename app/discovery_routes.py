"""The coverage chat. Taps, amounts and edits are saved with no AI call. A typed reply makes one AI call."""

from datetime import datetime, timezone

from flask import Blueprint, current_app, g, jsonify, redirect, render_template, request, url_for

from . import discovery
from .ai import client, discovery_ai
from .extensions import db
from .i18n import _
from .security import check_csrf, login_required

bp = Blueprint("discovery", __name__)


@bp.get("/discover")
@login_required
def index():
    discovery.start(g.user)
    return render_template("discover.html", state=discovery.snapshot(g.user), page_title="Your coverage",
                           confirmed=g.user.review_confirmed_at is not None)


@bp.get("/discover/state")
@login_required
def state():
    discovery.start(g.user)
    return jsonify(discovery.snapshot(g.user))


def _reply(user, row, extra=None):
    db.session.commit()
    return jsonify({**discovery.snapshot(user), **(extra or {})})


def _text_turn(user, row, text, extra):
    current = row.current or {}
    asked = current if current.get("kind") == "choice" else ((row.pending or {}).get("asked") or {})
    field = asked.get("field")
    if not field:
        return False
    discovery.add_turns(row, {"who": "me", "text": text})
    row.pending = None
    row.current = asked
    # An exact age needs no AI and no confirmation: the customer typed the number.
    if field == "q1" and discovery.parse_age(text) and len(text.split()) <= 4:
        age = discovery.parse_age(text)
        discovery.set_value(user, "q1", discovery.band_for_age(age))
        discovery.advance(user, row, ack=_("Got it, {age}.", age=age))
        return True
    result, source = None, "local"
    try:
        result, source = discovery_ai.interpret(user, field, text), "ai"
    except client.AIUnavailable as exc:
        extra["fallback"] = exc.reason
    except discovery_ai.InvalidOutput as exc:
        extra["fallback"] = "invalid_output"
        current_app.logger.warning("discovery ai output rejected: %s", exc.reason)
    if result is None:
        result = {"ack": None, "updates": discovery.local_interpret(field, text), "next": None}
    extra["source"] = source
    updates = result["updates"]
    if not updates:
        discovery.add_turns(row, {"who": "ai", "text": _("I did not quite catch that. Tap an answer, or say it another way.")})
        return True
    # Only the customer's Yes makes an understood answer count.
    row.pending = {"updates": updates, "asked": asked, "next": result.get("next")}
    payload = discovery.confirm_payload(updates, result.get("ack"))
    row.current = payload
    discovery.add_turns(row, {"who": "ai", "text": payload["text"]})
    return True


@bp.post("/discover/turn")
@login_required
def turn():
    check_csrf()
    data = request.get_json(silent=True) or {}
    user = g.user
    row = discovery.start(user)
    kind, extra = data.get("kind"), {}
    current = row.current or {}
    field = current.get("field")

    if kind == "choice" and current.get("kind") == "choice":
        value = data.get("value")
        if value == discovery.UNSURE:
            discovery.add_turns(row, {"who": "me", "text": _("Not sure")})
            discovery.set_unsure(user, field)
        elif any(c["value"] == value for c in current.get("chips", [])):
            label = next(c["label"] for c in current["chips"] if c["value"] == value)
            discovery.add_turns(row, {"who": "me", "text": label})
            discovery.set_value(user, field, value)
        else:
            return jsonify(error=_("That is not one of the answers.")), 400
        discovery.advance(user, row)
    elif kind == "text":
        text = " ".join(str(data.get("text") or "").split())[:300]
        if not text or current.get("kind") not in ("choice", "confirm"):
            return jsonify(error=_("Type something first.")), 400
        _text_turn(user, row, text, extra)
    elif kind == "confirm" and current.get("kind") == "confirm":
        pending = row.pending or {}
        if data.get("value") == "yes":
            discovery.add_turns(row, {"who": "me", "text": _("Yes, that's right")})
            for u in pending.get("updates", []):
                discovery.set_value(user, u["field"], u["value"])
            asked = pending.get("asked") or {}
            row.pending = None
            row.current = {**asked} if asked.get("edit") else {"kind": "choice"}
            discovery.advance(user, row, preferred=pending.get("next"), ack=_("Thanks, that is saved."))
        else:
            row.pending = None
            row.current = pending.get("asked") or {}
            discovery.add_turns(row, {"who": "me", "text": _("No")}, {"who": "ai", "text": _("No problem. Tap an answer, or type it again.")})
            if not row.current.get("field"):
                discovery.advance(user, row)
    elif kind == "finish" and current.get("kind") in ("choice", "confirm"):
        discovery.add_turns(row, {"who": "me", "text": _("Finish with what we have")})
        row.pending = None
        discovery._finish(user, row, _("Fine. Anything I do not know stays marked as not sure, and you can fill it in later. Your map is on the right."))
    elif kind == "edit":
        edit_field = data.get("field")
        if edit_field not in discovery.ORDER:
            return jsonify(error=_("Unknown topic.")), 400
        discovery.begin_edit(user, row, edit_field)
    else:
        return jsonify(error=_("That action is not available now.")), 400
    return _reply(user, row, extra)


@bp.post("/discover/confirm")
@login_required
def confirm():
    check_csrf()
    if g.user.review_confirmed_at is None:
        # Whatever the chat did not cover counts as "not sure", so the rest of the app has a complete profile.
        row = discovery.state_row(g.user)
        if not row.finished:
            discovery._finish(g.user, row)
        g.user.review_confirmed_at = datetime.now(timezone.utc)
        db.session.commit()
    return redirect(url_for("dashboard.index"))
