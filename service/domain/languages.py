"""Per-language activation and readback for complete caption edition packs.

The shelf keeps one global published pointer (the old release key).  Operators
can additionally pin a single complete edition to each language.  A viewer
query for a language is then served from exactly that one edition: the read
path slices edition contents by locale and never unions rows from two
editions for the same language, so cross-edition stitching is impossible.

Every switch is an upsert inside the caller's write transaction.  All
completeness and CAS checks happen before the pointer is written; a rejected
switch rolls the action back and leaves the language on its previous edition.
Pointers for other languages, audience profiles and evidence receipts are
never deleted or rewritten by a switch.
"""
import json

from ..codec import encode
from ..errors import ServiceError
from . import decisions, releases

# The eight languages that make up the pre-show release line.  Operators can
# register a different roster with register-caption-languages; unknown codes
# are accepted and auto-surfaced by the readback.
DEFAULT_LANGUAGES = ("zh-cn", "en", "ja", "ko", "fr", "de", "es", "ru")

LANGUAGE_NAMES = {
    "zh-cn": "简体中文",
    "en": "English",
    "ja": "日本語",
    "ko": "한국어",
    "fr": "Français",
    "de": "Deutsch",
    "es": "Español",
    "ru": "Русский",
}

# A complete audience path covers both stages and every ordered step in each.
SLOT_GRID = tuple((stage, step)
                  for stage in decisions.STAGES
                  for step in decisions.PARTS[stage])

MAX_LANGUAGES = 32


def language_key(value):
    """Canonical locale identifier shared with the query validator."""
    if not isinstance(value, str):
        raise ValueError("Language must be a string")
    return releases.key(value.strip().lower())


def configure(db):
    db.execute("""CREATE TABLE IF NOT EXISTS caption_languages (
        shelf TEXT NOT NULL REFERENCES live_shelf(id),
        language TEXT NOT NULL,
        name TEXT NOT NULL DEFAULT '',
        position INTEGER NOT NULL,
        PRIMARY KEY(shelf, language)
    )""")
    db.execute("""CREATE TABLE IF NOT EXISTS language_rollouts (
        shelf TEXT NOT NULL REFERENCES live_shelf(id),
        language TEXT NOT NULL,
        edition TEXT NOT NULL,
        previous_edition TEXT,
        generation INTEGER NOT NULL,
        clock INTEGER NOT NULL,
        report TEXT NOT NULL,
        switched_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        PRIMARY KEY(shelf, language),
        FOREIGN KEY(shelf, edition) REFERENCES editions(shelf, edition)
    )""")
    db.execute("""CREATE INDEX IF NOT EXISTS language_rollout_edition
                  ON language_rollouts(shelf, edition)""")


def _roster_rows(db, shelf_id):
    return db.execute(
        "SELECT language, name, position FROM caption_languages "
        "WHERE shelf=? ORDER BY position, language", (shelf_id,)).fetchall()


def _data_languages(db, shelf_id):
    """Distinct locales present in any revision of this shelf's editions."""
    languages = set()
    rows = db.execute(
        "SELECT record FROM document_revisions WHERE shelf=?", (shelf_id,)).fetchall()
    for row in rows:
        try:
            locale = json.loads(row["record"]).get("locale")
        except (ValueError, TypeError):
            continue
        if isinstance(locale, str) and locale.strip():
            try:
                languages.add(language_key(locale))
            except ValueError:
                continue
    return sorted(languages)


def roster(db, shelf):
    """Ordered language roster for a shelf.

    An explicit operator roster wins.  Without one, the roster is discovered
    from the locales actually stored in the shelf's materials plus any
    languages that already hold explicit rollout pointers; an empty shelf
    falls back to the canonical eight of the pre-show release line.
    """
    rows = _roster_rows(db, shelf["id"])
    if rows:
        return [row["language"] for row in rows]
    languages = _data_languages(db, shelf["id"])
    for row in db.execute(
            "SELECT language FROM language_rollouts WHERE shelf=? ORDER BY language",
            (shelf["id"],)):
        if row["language"] not in languages:
            languages.append(row["language"])
    if not languages:
        return list(DEFAULT_LANGUAGES)
    return languages


def resolve_edition(db, shelf, language):
    """Return ``(edition, source)`` serving ``language`` on this shelf.

    An explicit per-language rollout wins; otherwise the language keeps
    reading the shelf's global published key (the old edition).  ``edition``
    is ``None`` when nothing has been published for the shelf yet.
    """
    lang = language_key(language)
    row = db.execute(
        "SELECT edition FROM language_rollouts WHERE shelf=? AND language=?",
        (shelf["id"], lang)).fetchone()
    if row is not None:
        return row["edition"], "language-rollout"
    if shelf["active"]:
        return shelf["active"], "shelf-active"
    return None, "unpublished"


def pack_report(db, shelf, edition, language, clock=None):
    """Coverage report of one edition's single-language pack.

    Completeness means every canonical ``(stage, step)`` slot has at least
    one in-window document tagged with the language, and no control group
    carries conflicting instruction text.  The report is a pure read: it
    never changes activation state.
    """
    lang = language_key(language)
    target = db.execute(
        "SELECT edition FROM editions WHERE shelf=? AND edition=?",
        (shelf["id"], releases.key(edition))).fetchone()
    if target is None:
        raise ServiceError(404, "draft_unknown", "Edition has not been staged")
    at = shelf["clock"] if clock is None else releases.integer(clock, 0)
    rows = db.execute("""
        SELECT d.document, d.scope, d.starts, d.until, d.record
        FROM edition_contents AS c
        JOIN document_revisions AS d
          ON d.shelf = c.shelf AND d.document = c.document AND d.digest = c.digest
        WHERE c.shelf = ? AND c.edition = ?
        ORDER BY d.document
    """, (shelf["id"], target["edition"])).fetchall()

    slots = {slot: [] for slot in SLOT_GRID}
    documents = []
    for row in rows:
        payload = json.loads(row["record"])
        if str(payload.get("locale", "")).lower() != lang:
            continue
        if not (row["starts"] <= at < row["until"]):
            continue
        documents.append(row["document"])
        slot = (payload.get("stage"), payload.get("step"))
        if slot in slots:
            slots[slot].append({
                "document": row["document"],
                "control": payload.get("control"),
                "instruction": payload.get("instruction", ""),
            })

    slot_reports, missing, conflicts = [], [], []
    for stage, step in SLOT_GRID:
        covers = slots[(stage, step)]
        groups = {}
        for cover in covers:
            groups.setdefault(cover["control"], set()).add(cover["instruction"])
        slot_conflicts = sorted(f"{stage}:{step}:{control or 'unspecified'}"
                                for control, phrases in groups.items() if len(phrases) > 1)
        slot_reports.append({
            "stage": stage,
            "step": step,
            "covered": bool(covers),
            "documents": sorted({cover["document"] for cover in covers}),
            "instructions": sorted({cover["instruction"] for cover in covers}),
            "conflicts": slot_conflicts,
        })
        if not covers:
            missing.append(f"{stage}:{step}")
        conflicts.extend(slot_conflicts)

    return {
        "shelf": shelf["id"],
        "language": lang,
        "edition": target["edition"],
        "clock": at,
        "document_count": len(set(documents)),
        "documents": sorted(set(documents)),
        "slots": slot_reports,
        "missing_slots": missing,
        "conflicts": conflicts,
        "complete": not missing and not conflicts,
    }


def _language_name(db, shelf_id, language):
    row = db.execute(
        "SELECT name FROM caption_languages WHERE shelf=? AND language=?",
        (shelf_id, language)).fetchone()
    if row is not None and row["name"]:
        return row["name"]
    return LANGUAGE_NAMES.get(language, "")


def language_view(db, shelf, language, report=None):
    """Readback projection for one language's current serving edition."""
    lang = language_key(language)
    edition, source = resolve_edition(db, shelf, lang)
    rollout = db.execute(
        "SELECT edition, previous_edition, generation, clock, report, switched_at "
        "FROM language_rollouts WHERE shelf=? AND language=?",
        (shelf["id"], lang)).fetchone()
    pack = report
    if pack is None and edition:
        pack = pack_report(db, shelf, edition, lang)
    return {
        "language": lang,
        "name": _language_name(db, shelf["id"], lang),
        "activated": rollout is not None,
        "edition": edition,
        "source": source,
        "complete": bool(pack and pack["complete"]),
        "document_count": pack["document_count"] if pack else 0,
        "missing_slots": pack["missing_slots"] if pack else list(
            f"{stage}:{step}" for stage, step in SLOT_GRID),
        "conflicts": pack["conflicts"] if pack else [],
        "previous_edition": rollout["previous_edition"] if rollout else None,
        "rollout_generation": rollout["generation"] if rollout else None,
        "switched_at": rollout["switched_at"] if rollout else None,
        "pack": pack,
    }


def register_roster(db, data):
    """Declare the supported language roster for a shelf (upsert only)."""
    releases.fields(data, ("shelf", "languages"))
    shelf = releases.head(db, data["shelf"])
    raw = data["languages"]
    if not isinstance(raw, list) or not 1 <= len(raw) <= MAX_LANGUAGES:
        raise ValueError(f"Provide between 1 and {MAX_LANGUAGES} languages")
    entries, seen = [], set()
    for item in raw:
        if isinstance(item, str):
            code, name = language_key(item), LANGUAGE_NAMES.get(language_key(item), "")
        elif isinstance(item, dict):
            if set(item) - {"language", "name"} or "language" not in item:
                raise ValueError("Language entry needs language and optional name")
            code = language_key(item["language"])
            name = releases.text(item["name"], 40) if item.get("name") is not None else ""
        else:
            raise ValueError("Each language must be a code string or {language, name}")
        if code in seen:
            raise ValueError("Duplicate language")
        seen.add(code)
        entries.append((code, name))
    for position, (code, name) in enumerate(entries):
        db.execute("""
            INSERT INTO caption_languages(shelf, language, name, position)
            VALUES(?, ?, ?, ?)
            ON CONFLICT(shelf, language) DO UPDATE SET
                name = excluded.name, position = excluded.position
        """, (shelf["id"], code, name, position))
    return {"shelf": shelf["id"], "count": len(entries),
            "languages": [{"language": code, "name": name} for code, name in entries]}


def list_rollouts(db, data):
    """Read back every roster language's active edition and pack readiness."""
    releases.fields(data, ("shelf",))
    shelf = releases.head(db, data["shelf"])
    languages = roster(db, shelf)
    views = [language_view(db, shelf, lang) for lang in languages]
    activated = sum(1 for view in views if view["activated"])
    return {
        "shelf": shelf["id"],
        "shelf_active": shelf["active"],
        "generation": shelf["generation"],
        "clock": shelf["clock"],
        "count": len(views),
        "activated_count": activated,
        "all_complete": all(view["complete"] for view in views),
        "languages": views,
    }


def show(db, data):
    """Read back one language's current edition pointer and pack report."""
    releases.fields(data, ("shelf", "language"))
    shelf = releases.head(db, data["shelf"])
    view = language_view(db, shelf, data["language"])
    return {"shelf": shelf["id"], "shelf_active": shelf["active"],
            "generation": shelf["generation"], "clock": shelf["clock"], **view}


def inspect_pack(db, data):
    """Validate a staged edition's language pack without activating it."""
    releases.fields(data, ("shelf", "language", "edition"), ("clock",))
    shelf = releases.head(db, data["shelf"])
    return pack_report(db, shelf, data["edition"], data["language"], data.get("clock"))


def _preflight(db, shelf, language, edition, expected_edition=None,
               expected_generation=None, clock=None):
    """Validate a switch and return everything the write needs.

    Raises ServiceError before any pointer row is touched.
    """
    lang = language_key(language)
    target_edition = releases.key(edition)
    target = db.execute(
        "SELECT 1 FROM editions WHERE shelf=? AND edition=?",
        (shelf["id"], target_edition)).fetchone()
    if target is None:
        raise ServiceError(404, "draft_unknown", "Edition has not been staged")
    if expected_generation is not None:
        wanted_generation = releases.integer(expected_generation)
        if shelf["generation"] != wanted_generation:
            raise ServiceError(409, "generation_moved",
                               "Refresh the shelf generation before enabling")
    current_edition, _source = resolve_edition(db, shelf, lang)
    if expected_edition is not None:
        wanted_current = releases.key(expected_edition)
        if current_edition != wanted_current:
            raise ServiceError(
                409, "language_edition_moved",
                f"Language {lang} currently serves {current_edition or 'no edition'}; "
                f"expected {wanted_current}")
    report = pack_report(db, shelf, target_edition, lang, clock)
    if report["missing_slots"]:
        raise ServiceError(
            422, "language_pack_incomplete",
            f"Language {lang} edition {target_edition} is not a complete pack; "
            f"missing slots: {', '.join(report['missing_slots'])}")
    if report["conflicts"]:
        raise ServiceError(
            422, "language_pack_conflict",
            f"Language {lang} edition {target_edition} has conflicting instructions; "
            f"conflicting slots: {', '.join(report['conflicts'])}")
    existing = db.execute(
        "SELECT edition, previous_edition FROM language_rollouts "
        "WHERE shelf=? AND language=?", (shelf["id"], lang)).fetchone()
    return lang, target_edition, report, current_edition, existing


def _apply_switch(db, shelf, lang, target_edition, report, current_edition, existing):
    """Upsert one pointer.  Returns the per-language switch summary."""
    if existing is not None and existing["edition"] == target_edition:
        # Re-enabling the pinned edition is a no-op and keeps its history anchor.
        return {"language": lang, "edition": target_edition,
                "previous_edition": existing["previous_edition"] or current_edition,
                "changed": False, "activated": True,
                "document_count": report["document_count"]}
    previous_edition = existing["edition"] if existing is not None else current_edition
    db.execute("""
        INSERT INTO language_rollouts(
            shelf, language, edition, previous_edition, generation, clock, report)
        VALUES(?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(shelf, language) DO UPDATE SET
            edition = excluded.edition,
            previous_edition = excluded.previous_edition,
            generation = excluded.generation,
            clock = excluded.clock,
            report = excluded.report,
            switched_at = CURRENT_TIMESTAMP
    """, (shelf["id"], lang, target_edition, previous_edition,
          shelf["generation"], report["clock"], encode(report)))
    return {"language": lang, "edition": target_edition,
            "previous_edition": previous_edition,
            "changed": current_edition != target_edition,
            "activated": True, "document_count": report["document_count"]}


def enable(db, data):
    """Enable one complete edition for one language (atomic per-language cutover)."""
    releases.fields(data, ("shelf", "language", "edition"),
                    ("expected_edition", "expected_generation", "clock"))
    shelf = releases.head(db, data["shelf"])
    prepared = _preflight(db, shelf, data["language"], data["edition"],
                          data.get("expected_edition"), data.get("expected_generation"),
                          data.get("clock"))
    lang, edition, report, current_edition, existing = prepared
    summary = _apply_switch(db, shelf, lang, edition, report, current_edition, existing)
    view = language_view(db, shelf, lang, report=report)
    return {"shelf": shelf["id"], **summary, "generation": shelf["generation"],
            "clock": report["clock"], "complete": True, "report": report, "readback": view}


def _batch_selections(db, shelf, data):
    """Parse and normalize the two bulk-input shapes into selections."""
    if data.get("selections") is not None and data.get("edition") is not None:
        raise ValueError("Use either selections or edition, not both")
    if data.get("selections") is not None:
        raw_selections = data["selections"]
        if not isinstance(raw_selections, list) or not 1 <= len(raw_selections) <= MAX_LANGUAGES:
            raise ValueError(f"Provide between 1 and {MAX_LANGUAGES} selections")
        selections = []
        seen = set()
        for item in raw_selections:
            if not isinstance(item, dict):
                raise ValueError("Each selection must be an object")
            releases.fields(item, ("language", "edition"), ("expected_edition", "clock"))
            lang = language_key(item["language"])
            if lang in seen:
                raise ValueError("Duplicate language in selections")
            seen.add(lang)
            selections.append(item)
        return selections
    if data.get("edition") is not None:
        edition = releases.key(data["edition"])
        if data.get("languages") is not None:
            raw_languages = data["languages"]
            if not isinstance(raw_languages, list) or not 1 <= len(raw_languages) <= MAX_LANGUAGES:
                raise ValueError(f"Provide between 1 and {MAX_LANGUAGES} languages")
            languages = []
            for value in raw_languages:
                lang = language_key(value)
                if lang in languages:
                    raise ValueError("Duplicate language")
                languages.append(lang)
        else:
            languages = roster(db, shelf)
        return [{"language": lang, "edition": edition} for lang in languages]
    raise ValueError("Provide selections or edition")


def _prepare_batch(db, shelf, data):
    """Validate every batch selection before any pointer is written."""
    selections = _batch_selections(db, shelf, data)
    prepared = []
    for item in selections:
        prepared.append(_preflight(
            db, shelf, item["language"], item["edition"],
            item.get("expected_edition"), data.get("expected_generation"),
            item.get("clock")))
    return selections, prepared


def plan_bulk(db, data):
    """Dry-run a unified enablement: return pack reports and switch summaries.

    Performs every completeness check but writes nothing.  Unlike the apply
    action, an incomplete or unknown selection is reported per language instead
    of rejecting the whole plan, so the operator can see exactly which
    languages are ready and which slots are missing before committing.
    """
    releases.fields(data, ("shelf",), ("selections", "edition", "languages",
                                       "expected_generation"))
    shelf = releases.head(db, data["shelf"])
    selections = _batch_selections(db, shelf, data)
    planned = []
    for item in selections:
        lang = language_key(item["language"])
        target_edition = releases.key(item["edition"])
        current_edition, _source = resolve_edition(db, shelf, lang)
        entry = {"language": lang, "edition": target_edition,
                 "current_edition": current_edition,
                 "would_change": current_edition != target_edition,
                 "complete": False, "document_count": 0,
                 "missing_slots": [f"{stage}:{step}" for stage, step in SLOT_GRID],
                 "conflicts": [], "error": None}
        try:
            report = pack_report(db, shelf, target_edition, lang, item.get("clock"))
        except ServiceError as exc:
            entry["error"] = exc.code
        else:
            entry.update({"complete": report["complete"],
                          "document_count": report["document_count"],
                          "missing_slots": report["missing_slots"],
                          "conflicts": report["conflicts"]})
        planned.append(entry)
    return {"shelf": shelf["id"], "count": len(planned),
            "ready_count": sum(1 for item in planned if item["complete"]),
            "all_ready": all(item["complete"] for item in planned), "plan": planned}


def enable_bulk(db, data):
    """Unified enablement of several languages in one atomic transaction.

    Two input shapes are supported:

    * ``selections``: ``[{"language": "en", "edition": "en-pack"}, ...]`` with
      optional per-selection ``expected_edition``; or
    * ``edition`` (+ optional ``languages``): point every roster language at
      the same complete release edition.

    Every selection is validated before any pointer is written, so a single
    incomplete language rejects the whole unified switch and every language
    keeps its previous edition.  Use ``enable-caption-language`` for staged
    rollout of already-ready languages instead.
    """
    releases.fields(data, ("shelf",), ("selections", "edition", "languages",
                                       "expected_generation"))
    shelf = releases.head(db, data["shelf"])
    _selections, prepared = _prepare_batch(db, shelf, data)
    results = [_apply_switch(db, shelf, *part) for part in prepared]
    return {
        "shelf": shelf["id"],
        "count": len(results),
        "changed_count": sum(1 for result in results if result["changed"]),
        "results": results,
        "languages": [language_view(db, shelf, result["language"]) for result in results],
    }
