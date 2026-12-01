"""Interface language for the client app.

The English text is the key: `_("Save preferences")` returns the user's translation, or the English text if no
translation exists, so a missing string never breaks a page. Placeholders use str.format names:
`_("{n} plans", n=3)`. Translations live in app/translations/strings.json as
{"English text": {"zh": "...", "ms": "...", "ta": "..."}}.

Only signed-in clients get a translated interface. Logged-out pages (login, sign-up) and the FC portal stay in
English. Product and plan names (PRUShield and so on), quoted policy wording and user-entered text are never passed
through here.

JS files call `tr("English text")` (app/static/js/i18n.js). The strings they use are found by scanning the JS files
for tr("...") at start-up, and only those are sent to the page.
"""

import json
import re
from pathlib import Path

from flask import g, has_request_context

LANGUAGES = (("en", "English"), ("zh", "中文 (Chinese)"), ("ms", "Bahasa Melayu"), ("ta", "தமிழ் (Tamil)"))
CODES = tuple(code for code, _ in LANGUAGES)
HTML_LANG = {"en": "en", "zh": "zh-Hans", "ms": "ms", "ta": "ta"}
# The name given to the AI when it should reply in the user's language.
AI_LANGUAGE_NAMES = {"en": "English", "zh": "Simplified Chinese", "ms": "Bahasa Melayu (Malay)", "ta": "Tamil"}

_ROOT = Path(__file__).parent
_STRINGS_FILE = _ROOT / "translations" / "strings.json"
_JS_DIR = _ROOT / "static" / "js"
_JS_CALL = re.compile(r"""\btr\(\s*(["'])((?:\\.|(?!\1).)*)\1""")

_catalog = {}     # {"zh": {"English": "中文"}, ...}
_js_keys = ()


def load():
    """Read the translations and the list of strings the JS files use. Called once by create_app."""
    global _catalog, _js_keys
    raw = json.loads(_STRINGS_FILE.read_text(encoding="utf-8")) if _STRINGS_FILE.exists() else {}
    _catalog = {code: {} for code in CODES if code != "en"}
    for english, by_lang in raw.items():
        for code, text in by_lang.items():
            if code in _catalog and text:
                _catalog[code][english] = text
    keys = set()
    for path in _JS_DIR.glob("*.js"):
        if path.name == "i18n.js":
            continue
        for match in _JS_CALL.finditer(path.read_text(encoding="utf-8")):
            keys.add(json.loads('"' + match.group(2).replace('\\\'', "'") + '"'))
    _js_keys = tuple(sorted(keys))


def current_language():
    """The interface language for this request: the client's saved language, otherwise English."""
    if not has_request_context():
        return "en"
    user = g.get("user")
    if user is None or user.role != "client":
        return "en"
    return user.language if user.language in CODES else "en"


def translate(text, language, /, **values):
    """`text` in `language`, with {placeholders} filled. Falls back to English if a translation is missing or broken."""
    if not isinstance(text, str):
        return text
    out = _catalog.get(language, {}).get(text, text) if language != "en" else text
    if not values:
        return out
    try:
        return out.format(**values)
    except (KeyError, IndexError, ValueError):
        return text.format(**values)


def gettext(text, /, **values):
    return translate(text, current_language(), **values)


_ = gettext


def N_(text):
    """Marks an English string for translation without translating it now (module constants). Translate it where it
    is shown, with _(value) in the template or the view."""
    return text


_MONTHS = {
    "ms": ("Januari", "Februari", "Mac", "April", "Mei", "Jun", "Julai", "Ogos", "September", "Oktober", "November",
           "Disember"),
    "ta": ("ஜனவரி", "பிப்ரவரி", "மார்ச்", "ஏப்ரல்", "மே", "ஜூன்", "ஜூலை", "ஆகஸ்ட்", "செப்டம்பர்", "அக்டோபர்", "நவம்பர்",
           "டிசம்பர்"),
}


def format_date(value, time=False, long=False):
    """A date in the reader's language. English keeps the app's usual "05 Apr 2026" ("5 April 2026" when long)."""
    if value is None:
        return ""
    language = current_language()
    clock = value.strftime(" %H:%M") if time else ""
    if language == "zh":
        return f"{value.year}年{value.month}月{value.day}日" + clock
    if language in _MONTHS:
        return f"{value.day} {_MONTHS[language][value.month - 1]} {value.year}" + ("," + clock if time else "")
    if long:
        return f"{value.day} {value.strftime('%B %Y')}" + ("," + clock if time else "")
    return value.strftime("%d %b %Y") + ("," + clock if time else "")


def js_strings():
    """The translations the JS files need on this page, {} for English."""
    language = current_language()
    if language == "en":
        return {}
    table = _catalog.get(language, {})
    return {key: table[key] for key in _js_keys if key in table}


def missing(language):
    """English strings used in the code that have no translation in `language` (for the i18n-check command)."""
    return sorted(k for k in used_strings() if k not in _catalog.get(language, {}))


_PY_CALL = re.compile(r"""(?<![\w.])N?_\(\s*(["'])((?:\\.|(?!\1).)*)\1""")


# Modules whose plain string constants are shown to clients through _(value) in a template or view (labels, questions,
# rule reasons, messages). Their sentence-like strings count as "used" for the i18n-check command.
TEXT_MODULES = (
    "__init__.py", "questions.py", "priorities.py", "coverage_map.py", "discovery.py", "plan_match.py", "sharing.py",
    "sharing_routes.py", "settings_routes.py", "catalogue.py", "plans.py", "ask_routes.py", "compare.py",
    "comparison.py", "demo_data.py", "buy_routes.py", "meetings.py", "meeting_notes.py",
    "citation_viewer.py", "onboarding.py",
)
# Not interface text: code-like values, regexes, sentence fragments, and names that are never translated
# (products such as PRUShield, people, the insurer, language names).
_CODE_LIKE = re.compile(r"^[a-z0-9_./:-]*$|^[A-Z0-9_]+$|https?:|%[(s]|\{\}|\||\\b|^\W|\s$|^PRU|^S\$$|is not set\. Copy")
_NOT_TEXT = re.compile(r"\]\?|max-age=")
NEVER_TRANSLATED = {"Bahasa Melayu", "English", "Cache-Control", "Lax", "FC-2048", "FC-3117", "Daniel Koh", "Jane Tan", "Demo Insurer", "Client #", "Quiz result",
                    "client already has a different FC"}


def _module_strings(path):
    import ast

    tree = ast.parse(path.read_text(encoding="utf-8"))
    docstrings = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.ClassDef, ast.AsyncFunctionDef)):
            body = getattr(node, "body", [])
            if body and isinstance(body[0], ast.Expr) and isinstance(getattr(body[0], "value", None), ast.Constant):
                docstrings.add(id(body[0].value))
    out = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docstrings:
            text = node.value
            if (re.search(r"[A-Za-z]", text) and (" " in text or text[:1].isupper()) and not _CODE_LIKE.search(text)
                    and text not in NEVER_TRANSLATED):
                out.add(text)
    return out


def used_strings():
    """Every string passed to _() or N_() in templates and Python, tr() in JS, and the text constants in
    TEXT_MODULES."""
    found = set(_js_keys)
    for name in TEXT_MODULES:
        found |= _module_strings(_ROOT / name)
    files = list((_ROOT / "templates").rglob("*.html")) + [p for p in _ROOT.rglob("*.py") if p.name != "i18n.py"]
    for path in files:
        for match in _PY_CALL.finditer(path.read_text(encoding="utf-8")):
            quote, body = match.group(1), match.group(2)
            if body.endswith(" "):     # the first part of an implicitly joined string; the AST scan has the whole
                continue
            found.add(body.replace("\\" + quote, quote).replace("\\n", "\n"))
    return {text for text in found if text not in NEVER_TRANSLATED and not _NOT_TEXT.search(text)}
