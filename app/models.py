from datetime import datetime, timezone

from sqlalchemy import CheckConstraint, UniqueConstraint, event

from .extensions import db


def utcnow():
    return datetime.now(timezone.utc)


class User(db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    full_name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(254), nullable=False, unique=True)
    password_hash = db.Column(db.String(255), nullable=False)
    # Shared by the client app and the future FC portal (design.md section 5).
    role = db.Column(db.String(10), nullable=False, default="client", server_default="client")
    language = db.Column(db.String(5), nullable=False, default="en", server_default="en")
    # Set when the user confirms the review screen. Gates dashboard and other pages.
    review_confirmed_at = db.Column(db.DateTime(timezone=True))
    # Set the first time the dashboard is shown. Drives "Welcome" vs "Welcome back".
    dashboard_first_seen_at = db.Column(db.DateTime(timezone=True))
    is_demo = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)

    answers = db.relationship(
        "QuestionnaireAnswer", back_populates="user", cascade="all, delete-orphan"
    )

    __table_args__ = (CheckConstraint("role IN ('client', 'fc')", name="ck_users_role"),)

    @property
    def first_name(self):
        parts = self.full_name.split()
        return parts[0] if parts else self.full_name


class QuestionnaireAnswer(db.Model):
    """One row per user and question. A skipped question has status 'skipped'."""

    __tablename__ = "questionnaire_answers"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    question_id = db.Column(db.String(10), nullable=False)
    status = db.Column(db.String(10), nullable=False)
    # List of option keys. One item for now (single-select); a list keeps the
    # design.md model (selected[]) so multi-select can come later.
    selected = db.Column(db.JSON, nullable=False, default=list)
    other_text = db.Column(db.String(200))
    updated_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)

    user = db.relationship("User", back_populates="answers")

    __table_args__ = (
        UniqueConstraint("user_id", "question_id", name="uq_answer_user_question"),
        CheckConstraint("status IN ('answered', 'skipped')", name="ck_answer_status"),
    )


class Policy(db.Model):
    """Plan catalogue: imported Prudential plans (slug set) and the old fictional demo rows (is_demo)."""

    __tablename__ = "policies"

    id = db.Column(db.Integer, primary_key=True)
    insurer = db.Column(db.String(100), nullable=False)
    name = db.Column(db.String(100), nullable=False)
    type = db.Column(db.String(50), nullable=False)
    # NULL means the premium is not known. Never fill it with a guess.
    monthly_premium_cents = db.Column(db.Integer)
    description = db.Column(db.String(300), nullable=False)
    document_ref = db.Column(db.String(200))
    # Simulator inputs. death_cover_cents: 0 means no death benefit, NULL means not set.
    # cover_ends_at_age: last age the cover applies; NULL means it does not expire.
    death_cover_cents = db.Column(db.BigInteger)
    cover_ends_at_age = db.Column(db.Integer)
    is_demo = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())
    # Hidden rows stay in the database (flags and scenarios point at them) but are not in user-facing lists.
    is_hidden = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())
    # Prudential catalogue fields (prudential-catalogue.json). slug is NULL for the demo rows.
    slug = db.Column(db.String(100), unique=True)
    kind = db.Column(db.String(30))
    categories = db.Column(db.JSON)
    catalogue_status = db.Column(db.String(50))
    coverage_focus = db.Column(db.Text)
    contract_status = db.Column(db.String(50))
    product_url = db.Column(db.String(500))
    applicable_base_plans = db.Column(db.JSON)  # plan names, as written in the catalogue
    catalogue_as_of = db.Column(db.Date)


class Document(db.Model):
    """A source document listed in the catalogue (brochure, sample contract, rate-table page...)."""

    __tablename__ = "documents"

    id = db.Column(db.Integer, primary_key=True)
    doc_id = db.Column(db.String(120), nullable=False, unique=True)
    type = db.Column(db.String(60), nullable=False)
    url = db.Column(db.String(600))
    language = db.Column(db.String(10))
    version = db.Column(db.String(200))
    page_count = db.Column(db.Integer)
    sha256 = db.Column(db.String(64))
    local_path = db.Column(db.String(300))


class PlanDocument(db.Model):
    __tablename__ = "plan_documents"

    policy_id = db.Column(db.Integer, db.ForeignKey("policies.id", ondelete="CASCADE"), primary_key=True)
    document_id = db.Column(db.Integer, db.ForeignKey("documents.id", ondelete="CASCADE"), primary_key=True)
    position = db.Column(db.Integer, nullable=False, default=0)


class DocumentVersion(db.Model):
    """One ingested file: the exact bytes (sha256) that the stored paragraphs came from."""

    __tablename__ = "document_versions"

    id = db.Column(db.Integer, primary_key=True)
    document_id = db.Column(db.Integer, db.ForeignKey("documents.id", ondelete="CASCADE"), nullable=False)
    sha256 = db.Column(db.String(64), nullable=False)
    version = db.Column(db.String(200))
    page_count = db.Column(db.Integer, nullable=False)
    ingested_at = db.Column(db.DateTime(timezone=True), nullable=False, server_default=db.func.now())

    document = db.relationship("Document")

    __table_args__ = (UniqueConstraint("document_id", "sha256", name="uq_docversion_document_sha"),)


class Paragraph(db.Model):
    """A paragraph of a source PDF. bbox is in PDF points, origin top-left, pages are 1-based."""

    __tablename__ = "paragraphs"

    id = db.Column(db.Integer, primary_key=True)
    document_version_id = db.Column(
        db.Integer, db.ForeignKey("document_versions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    page = db.Column(db.Integer, nullable=False)
    ordinal = db.Column(db.Integer, nullable=False)  # position on the page
    x0 = db.Column(db.Float, nullable=False)
    y0 = db.Column(db.Float, nullable=False)
    x1 = db.Column(db.Float, nullable=False)
    y1 = db.Column(db.Float, nullable=False)
    text = db.Column(db.Text, nullable=False)  # whitespace-normalised
    paragraph_sha256 = db.Column(db.String(64), nullable=False)
    clause_number = db.Column(db.String(30))
    heading = db.Column(db.String(200))
    scope = db.Column(db.JSON, nullable=False)  # plan slugs this wording applies to

    document_version = db.relationship("DocumentVersion")

    __table_args__ = (UniqueConstraint("document_version_id", "page", "ordinal", name="uq_paragraph_position"),)

    @property
    def bbox(self):
        return (self.x0, self.y0, self.x1, self.y1)


CELL_STATES = ("included", "optional_rider", "unconfirmed", "not_included")


class PolicyClause(db.Model):
    """One numbered line of source wording on a page of a policy document."""

    __tablename__ = "policy_clauses"

    id = db.Column(db.Integer, primary_key=True)
    policy_id = db.Column(
        db.Integer, db.ForeignKey("policies.id", ondelete="CASCADE"), nullable=False, index=True
    )
    page = db.Column(db.Integer, nullable=False)
    clause = db.Column(db.String(20), nullable=False)
    line = db.Column(db.Integer, nullable=False)
    text = db.Column(db.String(500), nullable=False)

    policy = db.relationship("Policy")

    __table_args__ = (UniqueConstraint("policy_id", "page", "line", name="uq_clause_policy_page_line"),)


class ComparisonCell(db.Model):
    """One finding for one policy on one comparison row. A missing row means "not stated"."""

    __tablename__ = "comparison_cells"

    id = db.Column(db.Integer, primary_key=True)
    policy_id = db.Column(
        db.Integer, db.ForeignKey("policies.id", ondelete="CASCADE"), nullable=False, index=True
    )
    row_key = db.Column(db.String(40), nullable=False)
    state = db.Column(db.String(20), nullable=False)
    finding = db.Column(db.String(300), nullable=False)
    clause_id = db.Column(db.Integer, db.ForeignKey("policy_clauses.id", ondelete="SET NULL"))
    # Catalogue plans cite a paragraph of the ingested contract PDF instead of a demo clause.
    paragraph_id = db.Column(db.Integer, db.ForeignKey("paragraphs.id", ondelete="SET NULL"))
    # Hash of the retrieved paragraphs this finding was made from (so the cache knows when it is stale).
    paragraphs_hash = db.Column(db.String(64))

    policy = db.relationship("Policy")
    clause = db.relationship("PolicyClause")
    paragraph = db.relationship("Paragraph")

    __table_args__ = (
        UniqueConstraint("policy_id", "row_key", name="uq_cell_policy_row"),
        CheckConstraint(
            "state IN ('included', 'optional_rider', 'unconfirmed', 'not_included')",
            name="ck_cell_state",
        ),
        # Requirements R3: "Not included" only when the wording supports it.
        CheckConstraint(
            "state <> 'not_included' OR clause_id IS NOT NULL OR paragraph_id IS NOT NULL",
            name="ck_cell_not_included_cited",
        ),
    )


class ComparisonFlag(db.Model):
    """A client asked for an FC to verify an Unconfirmed cell. Stays private until sharing exists."""

    __tablename__ = "comparison_flags"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    policy_id = db.Column(db.Integer, db.ForeignKey("policies.id", ondelete="CASCADE"), nullable=False)
    row_key = db.Column(db.String(40), nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)

    __table_args__ = (
        UniqueConstraint("user_id", "policy_id", "row_key", name="uq_flag_user_policy_row"),
    )


class Scenario(db.Model):
    """The signed-in user's saved simulator scenario (one per user for now)."""

    __tablename__ = "scenarios"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    name = db.Column(db.String(80), nullable=False, default="My scenario")
    # Validated, parsed whole-dollar inputs: {"fields": {...}, "plans": [policy ids], "events": [...]}
    inputs = db.Column(db.JSON, nullable=False)
    # Result recalculated by Flask at save time.
    result = db.Column(db.JSON, nullable=False)
    updated_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)


# ---------- FC accounts, assignment and consent-based sharing ----------

SHARE_CATEGORIES = ("profile_answers", "simulator", "flagged_items")
SHARE_ACTIONS = ("granted", "revoked", "viewed")


class FCProfile(db.Model):
    """Extra details for a user whose role is 'fc'. Created by `flask create-fc` or `flask seed-demo`."""

    __tablename__ = "fc_profiles"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    referral_code = db.Column(db.String(20), nullable=False, unique=True)
    speciality = db.Column(db.String(120), nullable=False, default="")
    languages = db.Column(db.JSON, nullable=False, default=list)

    user = db.relationship("User")


class FCAssignment(db.Model):
    """The one FC a client has chosen. Created only when the client confirms sharing."""

    __tablename__ = "fc_assignments"

    id = db.Column(db.Integer, primary_key=True)
    client_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    fc_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    method = db.Column(db.String(10), nullable=False)
    assigned_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)

    __table_args__ = (CheckConstraint("method IN ('referral', 'random')", name="ck_assignment_method"),)


class ShareGrant(db.Model):
    """Permission for one FC to see one category of one client's data. revoked_at NULL means active."""

    __tablename__ = "share_grants"

    id = db.Column(db.Integer, primary_key=True)
    client_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    fc_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    category = db.Column(db.String(30), nullable=False)
    granted_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)
    revoked_at = db.Column(db.DateTime(timezone=True))

    __table_args__ = (
        CheckConstraint(
            "category IN ('profile_answers', 'simulator', 'flagged_items')", name="ck_grant_category"
        ),
        # One active grant per client, FC and category. A revoked row does not block a new grant.
        db.Index(
            "uq_active_grant", "client_id", "fc_id", "category",
            unique=True, postgresql_where=db.text("revoked_at IS NULL"),
        ),
    )


class ShareEvent(db.Model):
    """Append-only log of consent changes and FC views. The app only ever inserts rows here."""

    __tablename__ = "share_events"

    id = db.Column(db.Integer, primary_key=True)
    client_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    fc_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    category = db.Column(db.String(30), nullable=False)
    action = db.Column(db.String(10), nullable=False)
    at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)

    __table_args__ = (
        CheckConstraint("action IN ('granted', 'revoked', 'viewed')", name="ck_event_action"),
        CheckConstraint(
            "category IN ('profile_answers', 'simulator', 'flagged_items')", name="ck_event_category"
        ),
    )


@event.listens_for(ShareEvent, "before_update")
def _share_events_are_append_only(mapper, connection, target):
    raise RuntimeError("share_events is append-only: rows are never updated")


class PlanSummary(db.Model):
    """Cached plan summary, the same for every user (it is built from the plan's own clauses only).

    language "en" holds the source summary. Other languages are translations of the validated
    English statements. source "standard" with no statements means a translation was not available.
    """

    __tablename__ = "plan_summaries"

    id = db.Column(db.Integer, primary_key=True)
    policy_id = db.Column(
        db.Integer, db.ForeignKey("policies.id", ondelete="CASCADE"), nullable=False, index=True
    )
    language = db.Column(db.String(5), nullable=False)
    # [{"text": str, "clause_ids": [int, ...]}, ...]
    statements = db.Column(db.JSON, nullable=False, default=list)
    source = db.Column(db.String(10), nullable=False)
    # Why a standard summary was used (timeout, error, invalid_output, ...). NULL for AI summaries.
    reason = db.Column(db.String(30))
    # Hash of the plan, its clauses (and, for translations, the English text they came from).
    clauses_hash = db.Column(db.String(64), nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)

    __table_args__ = (
        UniqueConstraint("policy_id", "language", name="uq_summary_policy_language"),
        CheckConstraint("source IN ('ai', 'standard')", name="ck_summary_source"),
    )



# ---------- Week 7 prototype state (all of it can be reset by "Clear my data" or the FC demo reset) ----------

class UserSetting(db.Model):
    """Accessibility and language preferences. One row per user, created on first save."""

    __tablename__ = "user_settings"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, unique=True)
    text_size = db.Column(db.String(10), nullable=False, default="normal", server_default="normal")
    high_contrast = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())
    read_aloud = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())
    summary_language = db.Column(db.String(5), nullable=False, default="en", server_default="en")


class DiscoveryChat(db.Model):
    """The coverage conversation. Answers live in QuestionnaireAnswer; this keeps the transcript and where the chat is."""

    __tablename__ = "discovery_chats"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, unique=True)
    turns = db.Column(db.JSON, nullable=False, default=list)
    current = db.Column(db.JSON, nullable=False, default=dict)
    pending = db.Column(db.JSON)          # AI-understood answers waiting for the customer's Yes
    finished = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())
    updated_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)


class AskAnswer(db.Model):
    """Cached answer to one question about one demo plan. The same for every user (the model sees no client data)."""

    __tablename__ = "ask_answers"

    id = db.Column(db.Integer, primary_key=True)
    policy_id = db.Column(db.Integer, db.ForeignKey("policies.id", ondelete="CASCADE"), nullable=False, index=True)
    question_hash = db.Column(db.String(64), nullable=False)   # hash of the normalised question
    language = db.Column(db.String(5), nullable=False)
    clauses_hash = db.Column(db.String(64), nullable=False)    # the clause version the answer was checked against
    answer = db.Column(db.JSON, nullable=False)                # {"sufficient": bool, "statements": [...]}
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)

    __table_args__ = (
        UniqueConstraint("policy_id", "question_hash", "language", name="uq_ask_answer"),
    )


class AskHistory(db.Model):
    """What one user asked (cleared by "Clear my data")."""

    __tablename__ = "ask_history"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    policy_id = db.Column(db.Integer, db.ForeignKey("policies.id", ondelete="CASCADE"), nullable=False)
    kind = db.Column(db.String(10), nullable=False)             # "question" or "summary"
    question = db.Column(db.String(300))
    language = db.Column(db.String(5), nullable=False)
    outcome = db.Column(db.String(20), nullable=False)          # ai, cached, fallback
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)


class QuizAttempt(db.Model):
    """One run through the four-question check before buying a demo plan."""

    __tablename__ = "quiz_attempts"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    policy_id = db.Column(db.Integer, db.ForeignKey("policies.id", ondelete="CASCADE"), nullable=False)
    answers = db.Column(db.JSON, nullable=False, default=dict)  # {"1": option index, ...}
    finished = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())
    score = db.Column(db.Integer)
    passed = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)


class DemoPurchase(db.Model):
    """A confirmed DEMO checkout. No payment details exist anywhere and no money moves."""

    __tablename__ = "demo_purchases"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    policy_id = db.Column(db.Integer, db.ForeignKey("policies.id", ondelete="CASCADE"), nullable=False)
    quiz_attempt_id = db.Column(db.Integer, db.ForeignKey("quiz_attempts.id", ondelete="SET NULL"))
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)


class FCDemoState(db.Model):
    """The simulated incoming-client / meeting / ROA state for one FC. The client in it is fictional."""

    __tablename__ = "fc_demo_state"

    id = db.Column(db.Integer, primary_key=True)
    fc_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, unique=True)
    request_status = db.Column(db.String(10), nullable=False, default="pending", server_default="pending")
    meeting_status = db.Column(db.String(10), nullable=False, default="idle", server_default="idle")
    notes_added = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())
    roa_sections = db.Column(db.JSON)                           # edited text by section key; NULL = template as generated
    roa_status = db.Column(db.String(10), nullable=False, default="draft", server_default="draft")
    updated_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)



# ---------- Real meetings, notes and ROA drafts (Week 8) ----------

class Meeting(db.Model):
    """A video meeting between one client and the FC they are assigned to. Only those two may open it."""

    __tablename__ = "meetings"

    id = db.Column(db.Integer, primary_key=True)
    client_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    fc_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    title = db.Column(db.String(120), nullable=False)
    topic = db.Column(db.String(20), nullable=False, default="general", server_default="general")  # plan_comparison, coverage_review, general
    plan_ids = db.Column(db.JSON, nullable=False, default=list)           # demo plans discussed
    scheduled_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)
    status = db.Column(db.String(10), nullable=False, default="scheduled", server_default="scheduled")  # scheduled, live, ended
    epoch = db.Column(db.Integer, nullable=False, default=0, server_default="0")   # bumps on every join; clears stale call signals
    client_seen_at = db.Column(db.DateTime(timezone=True))
    fc_seen_at = db.Column(db.DateTime(timezone=True))
    client_rec = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())   # each side's recording consent
    fc_rec = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())
    recording_started = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())  # both agreed at some point
    started_at = db.Column(db.DateTime(timezone=True))
    ended_at = db.Column(db.DateTime(timezone=True))
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)

    client = db.relationship("User", foreign_keys=[client_id])
    fc = db.relationship("User", foreign_keys=[fc_id])


class MeetingSignal(db.Model):
    """One WebRTC signalling message (offer, answer or ICE candidate) for the current epoch of a meeting."""

    __tablename__ = "meeting_signals"

    id = db.Column(db.Integer, primary_key=True)
    meeting_id = db.Column(db.Integer, db.ForeignKey("meetings.id", ondelete="CASCADE"), nullable=False, index=True)
    epoch = db.Column(db.Integer, nullable=False)
    sender = db.Column(db.String(6), nullable=False)       # client or fc
    kind = db.Column(db.String(10), nullable=False)        # offer, answer, candidate
    payload = db.Column(db.Text, nullable=False)


class MeetingRecording(db.Model):
    """One consented audio segment captured in one participant's browser. Never shown to the customer.

    The raw `audio` bytes are deleted as soon as the segment is transcribed (the transcript is kept so a later
    summary can be retried without re-sending audio). If transcription fails, the audio is kept only until
    `expires_at` so a Retry is possible, then it is removed by `expire_failed_audio`. A NULL `audio` means the
    bytes are gone: either transcribed successfully or expired.
    """

    __tablename__ = "meeting_recordings"

    id = db.Column(db.Integer, primary_key=True)
    meeting_id = db.Column(db.Integer, db.ForeignKey("meetings.id", ondelete="CASCADE"), nullable=False, index=True)
    role = db.Column(db.String(6), nullable=False)         # client or fc
    audio = db.Column(db.LargeBinary)                      # NULL once transcribed or expired (see class docstring)
    mime = db.Column(db.String(60), nullable=False)
    started_ms = db.Column(db.BigInteger, nullable=False, default=0)   # when the segment began (browser clock)
    transcript = db.Column(db.JSON)                        # saved once transcribed, so it is never transcribed twice
    audio_deleted_at = db.Column(db.DateTime(timezone=True))          # when the raw bytes were removed
    expires_at = db.Column(db.DateTime(timezone=True))                # when un-transcribed audio becomes eligible for deletion
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)


class MeetingNote(db.Model):
    """The FC's notes for a meeting. Private until sent. The customer only ever sees `sent_json`."""

    __tablename__ = "meeting_notes"

    id = db.Column(db.Integer, primary_key=True)
    meeting_id = db.Column(db.Integer, db.ForeignKey("meetings.id", ondelete="CASCADE"), nullable=False, unique=True)
    process_status = db.Column(db.String(12), nullable=False, default="none", server_default="none")  # none, processing, ready, failed
    progress = db.Column(db.String(120))
    error = db.Column(db.String(40))
    transcript = db.Column(db.JSON)                        # merged transcript, FC only
    ai_draft = db.Column(db.JSON)                          # what the model proposed, kept as it was
    fc_draft = db.Column(db.JSON)                          # the FC's private working copy
    sent_json = db.Column(db.JSON)                         # snapshot the customer sees
    sent_at = db.Column(db.DateTime(timezone=True))
    discarded_at = db.Column(db.DateTime(timezone=True))
    updated_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)

    meeting = db.relationship("Meeting")


class GapFinding(db.Model):
    """One FC decision on a gap-analysis finding for one client.

    Findings are generated deterministically from data the client has shared (the saved simulator scenario for the
    cover shortfall/surplus, flagged comparison items that cite sample wording for possible overlaps). The FC confirms
    or dismisses each one, may add a note, and saves. `source_hash` is a snapshot of the data the finding was built
    from; if the live data changes after a confirmation, the finding is flagged for review and must not prefill the
    ROA until the FC confirms it again. Only confirmed, not-stale findings reach the ROA.
    """

    __tablename__ = "gap_findings"

    id = db.Column(db.Integer, primary_key=True)
    fc_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    client_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    # Stable key for one finding (e.g. "cover" or "overlap:<row_key>"). One decision per (fc, client, key).
    finding_key = db.Column(db.String(60), nullable=False)
    kind = db.Column(db.String(20), nullable=False)                      # cover | overlap
    status = db.Column(db.String(10), nullable=False, default="open", server_default="open")  # open | confirmed | dismissed
    note = db.Column(db.String(600))
    # Snapshot of the source this decision was made against, so a later change can be detected.
    source_hash = db.Column(db.String(64))
    decided_at = db.Column(db.DateTime(timezone=True))
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)

    __table_args__ = (
        UniqueConstraint("fc_id", "client_id", "finding_key", name="uq_gap_finding"),
        CheckConstraint("status IN ('open', 'confirmed', 'dismissed')", name="ck_gap_finding_status"),
        CheckConstraint("kind IN ('cover', 'overlap')", name="ck_gap_finding_kind"),
    )


class RoaDraft(db.Model):
    """A private Record of Advice draft for one meeting. Only the FC who owns it can open it."""

    __tablename__ = "roa_drafts"

    id = db.Column(db.Integer, primary_key=True)
    meeting_id = db.Column(db.Integer, db.ForeignKey("meetings.id", ondelete="CASCADE"), nullable=False, unique=True)
    fc_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    client_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    sections = db.Column(db.JSON, nullable=False, default=list)
    removed = db.Column(db.JSON, nullable=False, default=list)            # generated sections the FC removed
    recommendation = db.Column(db.Text)                                   # the FC's own words
    recommendation_approved = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())
    status = db.Column(db.String(10), nullable=False, default="draft", server_default="draft")  # draft, reviewed
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)

    meeting = db.relationship("Meeting")
