#!/usr/bin/env python3
"""Generate fixtures/language-rollout.json from the 96-material / 8-language
narrative dataset in tests/language_data.py.

Run from the repository root:

    python3 scripts/generate_language_fixture.py

The generated scenario is executed by:

    python3 -m service --db state/language-rollout.sqlite3 \
        demo --scenario fixtures/language-rollout.json
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tests import language_data as d  # noqa: E402


def step(action, data, expect=None, error=None):
    value = {"action": action, "data": data}
    if expect is not None:
        value["expect"] = expect
    if error is not None:
        value["error"] = error
    return value


def find(language, **changes):
    return {"shelf": d.SHELF, "actor": d.ACTOR, "channel": d.CHANNEL,
            "query": d.language_query(language, **changes)}


def path_decision(language, instructions):
    return {"state": "self_service_path", "issuable": True, "locale": language,
            "track": d.TRACK, "fallback": False,
            "instructions": [{"step": step, "instruction": text}
                             for step, text in zip(d.CHANGING_STEPS, instructions)]}


def main():
    steps = [
        step("open-evidence-shelf", {"shelf": d.SHELF, "clock": d.CLOCK}, {"clock": d.CLOCK}),
        step("register-audience", d.grant_payload(), {"epoch": 1}),
        step("register-caption-languages", {
            "shelf": d.SHELF,
            "languages": [{"language": code, "name": d.LANGUAGE_NAMES[code]} for code in d.LANGUAGES],
        }, {"count": 8}),
        step("stage-caption-guide-layouts", {
            "shelf": d.SHELF, "edition": d.OPENING_EDITION, "expected_generation": 0,
            "rows": d.opening_rows(),
        }, {"accepted": 96, "rejected": []}),
        step("publish-caption-guide-layouts", {
            "shelf": d.SHELF, "edition": d.OPENING_EDITION, "expected_generation": 0,
        }, {"generation": 1, "changed": True}),
        step("list-caption-languages", {"shelf": d.SHELF}, {
            "count": 8, "activated_count": 0, "all_complete": True,
            "shelf_active": d.OPENING_EDITION}),
        # English viewers are still on the old key before the per-language enable.
        step("find-caption-control-playbook", find("en"), {
            "edition": d.OPENING_EDITION, "decision": path_decision("en", d.OLD_REMOTE["en"])}),
        step("open-caption-layout-file", {
            **find("en"), "file": "en-question-file"},
            {"turn": 1, "decision": path_decision("en", d.OLD_REMOTE["en"])}),
        step("prepare-evidence-copy", {
            "file": "en-question-file", "actor": d.ACTOR, "turn": 1, "copy": "en-receipt-old"},
            {"copy": "en-receipt-old", "status": "pending"}),
        step("issue-evidence-copy", {
            "file": "en-question-file", "actor": d.ACTOR, "copy": "en-receipt-old"},
            {"copy": "en-receipt-old", "status": "issued"}),
        # A Chinese receipt exists on the unchanged old Chinese pack.
        step("open-caption-layout-file", {
            **find("zh-cn", words="字幕 语言 遥控器"), "file": "zh-question-file"},
            {"turn": 1, "decision": path_decision("zh-cn", d.OLD_REMOTE["zh-cn"])}),
        step("prepare-evidence-copy", {
            "file": "zh-question-file", "actor": d.ACTOR, "turn": 1, "copy": "zh-receipt-old"},
            {"copy": "zh-receipt-old", "status": "pending"}),
        step("issue-evidence-copy", {
            "file": "zh-question-file", "actor": d.ACTOR, "copy": "zh-receipt-old"},
            {"copy": "zh-receipt-old", "status": "issued"}),
        # Stage and enable the complete corrected English pack (staged rollout).
        step("stage-caption-guide-layouts", {
            "shelf": d.SHELF, "edition": d.EN_CORRECTED_EDITION, "expected_generation": 1,
            "rows": d.en_corrected_rows()}, {"accepted": 12}),
        step("check-caption-language-pack", {
            "shelf": d.SHELF, "language": "en", "edition": d.EN_CORRECTED_EDITION},
            {"complete": True, "document_count": 12, "language": "en",
             "edition": d.EN_CORRECTED_EDITION}),
        step("enable-caption-language", {
            "shelf": d.SHELF, "language": "en", "edition": d.EN_CORRECTED_EDITION,
            "expected_edition": d.OPENING_EDITION},
            {"changed": True, "edition": d.EN_CORRECTED_EDITION,
             "previous_edition": d.OPENING_EDITION}),
        step("find-caption-control-playbook", find("en"), {
            "edition": d.EN_CORRECTED_EDITION,
            "decision": path_decision("en", d.EN_CORRECTED_REMOTE)}),
        # The old English receipt stops issuing after its language switches.
        step("issue-evidence-copy", {
            "file": "en-question-file", "actor": d.ACTOR, "copy": "en-receipt-old"},
            error=410),
        # Chinese (still on the old key) keeps issuing receipts.
        step("issue-evidence-copy", {
            "file": "zh-question-file", "actor": d.ACTOR, "copy": "zh-receipt-old"},
            {"status": "issued"}),
        # Chinese re-proof draft is incomplete: the restoring path was withdrawn.
        step("stage-caption-guide-layouts", {
            "shelf": d.SHELF, "edition": d.ZH_REPROOF_EDITION, "expected_generation": 1,
            "rows": d.zh_reproof_rows()}, {"accepted": 12, "rejected": []}),
        step("check-caption-language-pack", {
            "shelf": d.SHELF, "language": "zh-cn", "edition": d.ZH_REPROOF_EDITION},
            {"complete": False, "language": "zh-cn", "edition": d.ZH_REPROOF_EDITION,
             "missing_slots": ["restoring-captions:open", "restoring-captions:enable",
                               "restoring-captions:confirm"]}),
        step("enable-caption-language", {
            "shelf": d.SHELF, "language": "zh-cn", "edition": d.ZH_REPROOF_EDITION},
            error=422),
        # Readback proves Chinese retained the old edition and English survived.
        step("show-caption-language", {"shelf": d.SHELF, "language": "zh-cn"}, {
            "language": "zh-cn", "edition": d.OPENING_EDITION,
            "source": "shelf-active", "activated": False}),
        step("show-caption-language", {"shelf": d.SHELF, "language": "en"}, {
            "language": "en", "edition": d.EN_CORRECTED_EDITION,
            "source": "language-rollout", "activated": True}),
        step("list-caption-languages", {"shelf": d.SHELF},
            {"count": 8, "activated_count": 1}),
        # Chinese proofreading finishes: stage the complete final Chinese pack.
        step("stage-caption-guide-layouts", {
            "shelf": d.SHELF, "edition": d.ZH_FINAL_EDITION, "expected_generation": 1,
            "rows": d.zh_final_rows()}, {"accepted": 12}),
        # Unified enablement of the whole roster in one atomic batch.
        step("enable-caption-languages", {"shelf": d.SHELF, "selections": [
            {"language": "en", "edition": d.EN_CORRECTED_EDITION},
            {"language": "zh-cn", "edition": d.ZH_FINAL_EDITION},
            *[{"language": code, "edition": d.OPENING_EDITION}
              for code in d.LANGUAGES if code not in ("en", "zh-cn")],
        ]}, {"count": 8}),
        step("list-caption-languages", {"shelf": d.SHELF},
            {"count": 8, "activated_count": 8, "all_complete": True}),
        step("find-caption-control-playbook",
             find("zh-cn", words="字幕 语言 遥控器"), {
                 "edition": d.ZH_FINAL_EDITION,
                 "decision": path_decision("zh-cn", d.ZH_FINAL_REMOTE)}),
        step("find-caption-control-playbook", find("ja"), {
            "edition": d.OPENING_EDITION, "decision": path_decision("ja", d.OLD_REMOTE["ja"])}),
        # The old Chinese receipt also stops once Chinese joins the unified cutover.
        step("issue-evidence-copy", {
            "file": "zh-question-file", "actor": d.ACTOR, "copy": "zh-receipt-old"},
            error=410),
    ]

    target = ROOT / "fixtures" / "language-rollout.json"
    target.write_text(json.dumps(steps, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {len(steps)} steps ({target.stat().st_size} bytes) to {target}")


if __name__ == "__main__":
    main()
