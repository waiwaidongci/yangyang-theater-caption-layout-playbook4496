"""Per-language enablement, readback, atomic switch and receipt isolation.

The narrative mirrors the pre-show rollout: the 96-row / 8-language old key is
live; the complete English correction can be enabled immediately; the
incomplete Chinese re-proof draft must be rejected without disturbing the
English rollout or any evidence receipt.
"""
from http.client import HTTPConnection
import json
from pathlib import Path
import subprocess
import sys
import time
from threading import Thread
import unittest

from service.http_api import ApiServer
from tests import language_data as data
from tests.test_cycle import EvidenceCase

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "language-rollout.json"


class LanguageRolloutTests(EvidenceCase):
    def setUp(self):
        super().setUp()
        data.seed_opening(self.app)

    def find_language(self, language, **changes):
        query = data.language_query(language, **changes)
        return self.call("find-caption-control-playbook", {
            "shelf": data.SHELF, "actor": data.ACTOR, "channel": data.CHANNEL,
            "query": query})

    def test_readback_reports_eight_complete_packs_on_old_key(self):
        roster = self.call("list-caption-languages", {"shelf": data.SHELF})
        self.assertEqual(roster["count"], 8)
        self.assertEqual(roster["activated_count"], 0)
        self.assertTrue(roster["all_complete"])
        self.assertEqual(roster["shelf_active"], data.OPENING_EDITION)
        by_language = {view["language"]: view for view in roster["languages"]}
        self.assertEqual(set(by_language), set(data.LANGUAGES))
        for language, view in by_language.items():
            self.assertEqual(view["edition"], data.OPENING_EDITION)
            self.assertEqual(view["source"], "shelf-active")
            self.assertFalse(view["activated"])
            self.assertTrue(view["complete"], language)
            self.assertEqual(view["document_count"], 12, language)
            self.assertEqual(view["missing_slots"], [])
            self.assertEqual(view["conflicts"], [])
        english = self.call("show-caption-language",
                            {"shelf": data.SHELF, "language": "EN"})
        self.assertEqual(english["language"], "en")
        self.assertEqual(english["name"], "English")
        self.assertEqual(english["edition"], data.OPENING_EDITION)

    def test_english_audience_still_reads_old_key_before_enable(self):
        answer = self.find_language("en")
        self.assertEqual(answer["edition"], data.OPENING_EDITION)
        self.assertEqual(answer["language_editions"], {"en": data.OPENING_EDITION})
        decision = answer["decision"]
        self.assertTrue(decision["issuable"])
        self.assertEqual(decision["locale"], "en")
        self.assertEqual([step["instruction"] for step in decision["instructions"]],
                         data.OLD_REMOTE["en"])
        self.assertTrue(answer["citations"])
        self.assertTrue(all(citation["edition"] == data.OPENING_EDITION
                            for citation in answer["citations"]))
        chinese = self.find_language("zh-cn", words="字幕 语言 遥控器")
        self.assertEqual(chinese["edition"], data.OPENING_EDITION)
        self.assertEqual([step["instruction"] for step in chinese["decision"]["instructions"]],
                         data.OLD_REMOTE["zh-cn"])

    def test_complete_english_pack_enables_only_english(self):
        staged = self.call("stage-caption-guide-layouts", {
            "shelf": data.SHELF, "edition": data.EN_CORRECTED_EDITION,
            "expected_generation": 1, "rows": data.en_corrected_rows()})
        self.assertEqual(staged["accepted"], 12)
        report = self.call("check-caption-language-pack", {
            "shelf": data.SHELF, "language": "en", "edition": data.EN_CORRECTED_EDITION})
        self.assertTrue(report["complete"])
        self.assertEqual(report["document_count"], 12)

        enabled = self.call("enable-caption-language", {
            "shelf": data.SHELF, "language": "en",
            "edition": data.EN_CORRECTED_EDITION,
            "expected_edition": data.OPENING_EDITION})
        self.assertTrue(enabled["changed"])
        self.assertEqual(enabled["previous_edition"], data.OPENING_EDITION)
        self.assertEqual(enabled["edition"], data.EN_CORRECTED_EDITION)
        self.assertTrue(enabled["readback"]["activated"])

        readback = self.call("list-caption-languages", {"shelf": data.SHELF})
        self.assertEqual(readback["activated_count"], 1)
        states = {view["language"]: view for view in readback["languages"]}
        self.assertEqual(states["en"]["edition"], data.EN_CORRECTED_EDITION)
        self.assertEqual(states["en"]["source"], "language-rollout")
        self.assertTrue(states["en"]["complete"])
        self.assertEqual(states["zh-cn"]["edition"], data.OPENING_EDITION)
        self.assertEqual(states["zh-cn"]["source"], "shelf-active")
        self.assertFalse(states["zh-cn"]["activated"])
        for language in ("ja", "ko", "fr", "de", "es", "ru"):
            self.assertEqual(states[language]["edition"], data.OPENING_EDITION)

        answer = self.find_language("en")
        self.assertEqual(answer["edition"], data.EN_CORRECTED_EDITION)
        self.assertEqual(answer["language_editions"]["en"], data.EN_CORRECTED_EDITION)
        self.assertEqual([step["instruction"] for step in answer["decision"]["instructions"]],
                         data.EN_CORRECTED_REMOTE)
        self.assertTrue(all(citation["edition"] == data.EN_CORRECTED_EDITION
                            for citation in answer["citations"]))
        # The cited revision is the corrected digest stored in the new edition.
        with self.app.storage.connection() as conn:
            old_digest = conn.execute(
                "SELECT d.digest FROM edition_contents c JOIN document_revisions d "
                "ON d.shelf=c.shelf AND d.document=c.document AND d.digest=c.digest "
                "WHERE c.shelf=? AND c.edition=? AND c.document=?",
                (data.SHELF, data.OPENING_EDITION,
                 data.changing_document("en", "confirm", "remote"))).fetchone()[0]
            new_digest = conn.execute(
                "SELECT d.digest FROM edition_contents c JOIN document_revisions d "
                "ON d.shelf=c.shelf AND d.document=c.document AND d.digest=c.digest "
                "WHERE c.shelf=? AND c.edition=? AND c.document=?",
                (data.SHELF, data.EN_CORRECTED_EDITION,
                 data.changing_document("en", "confirm", "remote"))).fetchone()[0]
        self.assertNotEqual(old_digest, new_digest)
        confirm_citation = next(c for c in answer["citations"]
                                if c["document"] == data.changing_document("en", "confirm", "remote"))
        self.assertEqual(confirm_citation["revision"], new_digest)
        self.assertNotEqual(confirm_citation["revision"], old_digest)

        # Chinese and the other languages keep the old key.
        chinese = self.find_language("zh-cn", words="字幕 语言 遥控器")
        self.assertEqual(chinese["edition"], data.OPENING_EDITION)
        self.assertEqual([step["instruction"] for step in chinese["decision"]["instructions"]],
                         data.OLD_REMOTE["zh-cn"])

    def test_alternative_locales_never_stitch_across_editions(self):
        self.call("stage-caption-guide-layouts", {
            "shelf": data.SHELF, "edition": data.EN_CORRECTED_EDITION,
            "expected_generation": 1, "rows": data.en_corrected_rows()})
        self.call("enable-caption-language", {
            "shelf": data.SHELF, "language": "en", "edition": data.EN_CORRECTED_EDITION})
        answer = self.find_language("en", alternatives=["zh-cn"])
        self.assertEqual(answer["edition"], data.EN_CORRECTED_EDITION)
        self.assertEqual(answer["language_editions"],
                         {"en": data.EN_CORRECTED_EDITION, "zh-cn": data.OPENING_EDITION})
        # The chosen primary-language path is complete inside the English pack;
        # every citation comes from that one edition.
        self.assertTrue(answer["decision"]["issuable"])
        self.assertEqual(answer["decision"]["locale"], "en")
        self.assertTrue(answer["citations"])
        self.assertEqual({citation["edition"] for citation in answer["citations"]},
                         {data.EN_CORRECTED_EDITION})

    def test_old_receipt_stops_with_language_switch_others_keep_issuing(self):
        en_query = data.language_query("en")
        zh_query = data.language_query("zh-cn", words="字幕 语言 遥控器")
        self.call("open-caption-layout-file", {
            "shelf": data.SHELF, "actor": data.ACTOR, "channel": data.CHANNEL,
            "file": "en-question-file", "query": en_query})
        self.call("prepare-evidence-copy", {
            "file": "en-question-file", "actor": data.ACTOR, "turn": 1, "copy": "en-receipt-1"})
        en_issued = self.call("issue-evidence-copy", {
            "file": "en-question-file", "actor": data.ACTOR, "copy": "en-receipt-1"})
        self.assertEqual(en_issued["status"], "issued")
        en_receipt = en_issued["receipt"]

        self.call("open-caption-layout-file", {
            "shelf": data.SHELF, "actor": data.ACTOR, "channel": data.CHANNEL,
            "file": "zh-question-file", "query": zh_query})
        self.call("prepare-evidence-copy", {
            "file": "zh-question-file", "actor": data.ACTOR, "turn": 1, "copy": "zh-receipt-1"})
        zh_issued = self.call("issue-evidence-copy", {
            "file": "zh-question-file", "actor": data.ACTOR, "copy": "zh-receipt-1"})
        self.assertEqual(zh_issued["status"], "issued")
        zh_receipt = zh_issued["receipt"]

        # Switch only English to its corrected complete pack.
        self.call("stage-caption-guide-layouts", {
            "shelf": data.SHELF, "edition": data.EN_CORRECTED_EDITION,
            "expected_generation": 1, "rows": data.en_corrected_rows()})
        self.call("enable-caption-language", {
            "shelf": data.SHELF, "language": "en", "edition": data.EN_CORRECTED_EDITION})

        # The English receipt bound to the old edition can no longer be issued.
        self.expect_error("issue-evidence-copy", {
            "file": "en-question-file", "actor": data.ACTOR, "copy": "en-receipt-1"},
            410, "copy_stale")
        # A fresh preparation against the stale English turn is blocked too.
        self.expect_error("prepare-evidence-copy", {
            "file": "en-question-file", "actor": data.ACTOR, "turn": 1, "copy": "en-receipt-2"},
            409, "review_required")

        # The Chinese language never switched: its old receipt re-issues with
        # the identical receipt fingerprint and a brand-new copy can be signed.
        zh_reissue = self.call("issue-evidence-copy", {
            "file": "zh-question-file", "actor": data.ACTOR, "copy": "zh-receipt-1"})
        self.assertEqual(zh_reissue["status"], "issued")
        self.assertEqual(zh_reissue["receipt"], zh_receipt)
        self.call("prepare-evidence-copy", {
            "file": "zh-question-file", "actor": data.ACTOR, "turn": 1, "copy": "zh-receipt-2"})
        zh_fresh = self.call("issue-evidence-copy", {
            "file": "zh-question-file", "actor": data.ACTOR, "copy": "zh-receipt-2"})
        self.assertEqual(zh_fresh["status"], "issued")
        self.assertNotEqual(zh_fresh["receipt"], zh_receipt)  # different copy id

        # Nothing was deleted: all receipts/copies and the English rollout survive.
        with self.app.storage.connection() as conn:
            copies = {row["id"]: row["status"] for row in conn.execute(
                "SELECT id, status FROM evidence_copies ORDER BY id")}
            rollouts = conn.execute("SELECT language, edition FROM language_rollouts").fetchall()
            languages = conn.execute("SELECT COUNT(*) AS n FROM caption_languages").fetchone()["n"]
        self.assertEqual(copies, {"en-receipt-1": "issued", "zh-receipt-1": "issued",
                                  "zh-receipt-2": "issued"})
        self.assertEqual([dict(row) for row in rollouts],
                         [{"language": "en", "edition": data.EN_CORRECTED_EDITION}])
        self.assertEqual(languages, 8)
        self.assertEqual(en_receipt, en_issued["receipt"])

    def test_failed_incomplete_chinese_switch_keeps_old_edition_and_other_rollouts(self):
        self.call("stage-caption-guide-layouts", {
            "shelf": data.SHELF, "edition": data.EN_CORRECTED_EDITION,
            "expected_generation": 1, "rows": data.en_corrected_rows()})
        self.call("enable-caption-language", {
            "shelf": data.SHELF, "language": "en", "edition": data.EN_CORRECTED_EDITION})

        staged = self.call("stage-caption-guide-layouts", {
            "shelf": data.SHELF, "edition": data.ZH_REPROOF_EDITION,
            "expected_generation": 1, "rows": data.zh_reproof_rows()})
        self.assertEqual(staged["accepted"], 12)
        report = self.call("check-caption-language-pack", {
            "shelf": data.SHELF, "language": "zh-cn", "edition": data.ZH_REPROOF_EDITION})
        self.assertFalse(report["complete"])
        self.assertIn("restoring-captions:open", report["missing_slots"])
        self.assertIn("restoring-captions:enable", report["missing_slots"])
        self.assertIn("restoring-captions:confirm", report["missing_slots"])

        self.expect_error("enable-caption-language", {
            "shelf": data.SHELF, "language": "zh-cn", "edition": data.ZH_REPROOF_EDITION},
            422, "language_pack_incomplete")

        zh = self.call("show-caption-language",
                       {"shelf": data.SHELF, "language": "zh-cn"})
        self.assertEqual(zh["edition"], data.OPENING_EDITION)
        self.assertEqual(zh["source"], "shelf-active")
        self.assertFalse(zh["activated"])
        en = self.call("show-caption-language",
                       {"shelf": data.SHELF, "language": "en"})
        self.assertEqual(en["edition"], data.EN_CORRECTED_EDITION)
        self.assertTrue(en["activated"])
        with self.app.storage.connection() as conn:
            count = conn.execute("SELECT COUNT(*) AS n FROM language_rollouts").fetchone()["n"]
        self.assertEqual(count, 1)

        # CAS conflicts are switch failures too: the pinned edition is retained.
        self.expect_error("enable-caption-language", {
            "shelf": data.SHELF, "language": "en", "edition": data.EN_CORRECTED_EDITION,
            "expected_edition": data.OPENING_EDITION}, 409, "language_edition_moved")
        self.expect_error("enable-caption-language", {
            "shelf": data.SHELF, "language": "en", "edition": data.EN_CORRECTED_EDITION,
            "expected_generation": 99}, 409, "generation_moved")
        self.expect_error("enable-caption-language", {
            "shelf": data.SHELF, "language": "zh-cn", "edition": "not-staged"},
            404, "draft_unknown")
        self.expect_error("enable-caption-language", {
            "shelf": data.SHELF, "language": "bad language!", "edition": data.OPENING_EDITION},
            422, "invalid_action_input")
        en_after = self.call("show-caption-language",
                             {"shelf": data.SHELF, "language": "en"})
        self.assertEqual(en_after["edition"], data.EN_CORRECTED_EDITION)

    def test_bulk_unified_enable_validates_all_then_switches_atomically(self):
        self.call("stage-caption-guide-layouts", {
            "shelf": data.SHELF, "edition": data.EN_CORRECTED_EDITION,
            "expected_generation": 1, "rows": data.en_corrected_rows()})
        self.call("stage-caption-guide-layouts", {
            "shelf": data.SHELF, "edition": data.ZH_FINAL_EDITION,
            "expected_generation": 1, "rows": data.zh_final_rows()})
        selections = [{"language": "en", "edition": data.EN_CORRECTED_EDITION},
                     {"language": "zh-cn", "edition": data.ZH_FINAL_EDITION}]
        selections += [{"language": code, "edition": data.OPENING_EDITION}
                       for code in data.LANGUAGES if code not in ("en", "zh-cn")]
        bulk = self.call("enable-caption-languages",
                         {"shelf": data.SHELF, "selections": selections})
        self.assertEqual(bulk["count"], 8)
        self.assertEqual(bulk["changed_count"], 2)
        readback = self.call("list-caption-languages", {"shelf": data.SHELF})
        self.assertEqual(readback["activated_count"], 8)
        self.assertTrue(readback["all_complete"])
        states = {view["language"]: view for view in readback["languages"]}
        self.assertEqual(states["en"]["edition"], data.EN_CORRECTED_EDITION)
        self.assertEqual(states["zh-cn"]["edition"], data.ZH_FINAL_EDITION)
        for code in ("ja", "ko", "fr", "de", "es", "ru"):
            self.assertEqual(states[code]["edition"], data.OPENING_EDITION)

        zh_answer = self.find_language("zh-cn", words="字幕 语言 遥控器")
        self.assertEqual(zh_answer["edition"], data.ZH_FINAL_EDITION)
        self.assertEqual([step["instruction"] for step in zh_answer["decision"]["instructions"]],
                         data.ZH_FINAL_REMOTE)

        # Replaying the same unified selection is a no-op for every language.
        again = self.call("enable-caption-languages",
                          {"shelf": data.SHELF, "selections": selections})
        self.assertEqual(again["changed_count"], 0)

    def test_bulk_rejects_whole_batch_when_one_pack_incomplete(self):
        self.call("stage-caption-guide-layouts", {
            "shelf": data.SHELF, "edition": data.ZH_REPROOF_EDITION,
            "expected_generation": 1, "rows": data.zh_reproof_rows()})
        self.expect_error("enable-caption-languages", {"shelf": data.SHELF, "selections": [
            {"language": "ja", "edition": data.OPENING_EDITION},
            {"language": "zh-cn", "edition": data.ZH_REPROOF_EDITION},
        ]}, 422, "language_pack_incomplete")
        readback = self.call("list-caption-languages", {"shelf": data.SHELF})
        self.assertEqual(readback["activated_count"], 0)
        with self.app.storage.connection() as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) AS n FROM language_rollouts").fetchone()["n"], 0)

    def test_bulk_common_edition_mode_enables_roster(self):
        bulk = self.call("enable-caption-languages", {
            "shelf": data.SHELF, "edition": data.OPENING_EDITION})
        self.assertEqual(bulk["count"], 8)
        self.assertEqual(bulk["changed_count"], 0)  # all already served by that edition
        readback = self.call("list-caption-languages", {"shelf": data.SHELF})
        self.assertEqual(readback["activated_count"], 8)
        self.assertTrue(readback["all_complete"])

    def test_plan_rollout_is_read_only_and_flags_incomplete_language(self):
        self.call("stage-caption-guide-layouts", {
            "shelf": data.SHELF, "edition": data.ZH_REPROOF_EDITION,
            "expected_generation": 1, "rows": data.zh_reproof_rows()})
        plan = self.call("plan-caption-language-rollout", {"shelf": data.SHELF, "selections": [
            {"language": "en", "edition": data.OPENING_EDITION},
            {"language": "zh-cn", "edition": data.ZH_REPROOF_EDITION},
        ]})
        self.assertEqual(plan["count"], 2)
        self.assertEqual(plan["ready_count"], 1)
        self.assertFalse(plan["all_ready"])
        by_language = {item["language"]: item for item in plan["plan"]}
        self.assertTrue(by_language["en"]["complete"])
        self.assertFalse(by_language["zh-cn"]["complete"])
        self.assertIn("restoring-captions:open", by_language["zh-cn"]["missing_slots"])
        # Planning wrote no pointers.
        readback = self.call("list-caption-languages", {"shelf": data.SHELF})
        self.assertEqual(readback["activated_count"], 0)

    def test_readback_and_retrieval_return_within_five_seconds(self):
        started = time.perf_counter()
        roster = self.call("list-caption-languages", {"shelf": data.SHELF})
        self.assertLess(time.perf_counter() - started, 5.0)
        self.assertEqual(roster["count"], 8)
        for language in data.LANGUAGES:
            started = time.perf_counter()
            view = self.call("show-caption-language",
                             {"shelf": data.SHELF, "language": language})
            self.assertLess(time.perf_counter() - started, 5.0)
            self.assertTrue(view["complete"])
            started = time.perf_counter()
            answer = self.find_language(language)
            self.assertLess(time.perf_counter() - started, 5.0)
            self.assertTrue(answer["decision"]["state"] in
                            {"self_service_path", "layout_steps_conflict", "layout_guide_incomplete"})

    def test_http_readback_routes_and_action_enable(self):
        server = ApiServer(("127.0.0.1", 0), self.app)
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        thread.start()
        try:
            def get(path):
                conn = HTTPConnection(*server.server_address, timeout=5)
                self.addCleanup(conn.close)
                conn.request("GET", path)
                response = conn.getresponse()
                return response.status, json.loads(response.read())

            status, body = get(f"/v1/caption-languages?shelf={data.SHELF}")
            self.assertEqual(status, 200)
            self.assertEqual(body["count"], 8)
            self.assertEqual(body["activated_count"], 0)

            status, body = get(f"/v1/caption-languages/en?shelf={data.SHELF}")
            self.assertEqual(status, 200)
            self.assertEqual(body["language"], "en")
            self.assertEqual(body["edition"], data.OPENING_EDITION)

            status, body = get("/v1/caption-languages")
            self.assertEqual(status, 400)
            self.assertEqual(body["error"]["code"], "invalid_query")

            conn = HTTPConnection(*server.server_address, timeout=5)
            self.addCleanup(conn.close)
            payload = json.dumps({"shelf": data.SHELF, "edition": data.EN_CORRECTED_EDITION,
                                  "expected_generation": 1, "rows": data.en_corrected_rows()})
            conn.request("POST", "/v1/actions/stage-caption-guide-layouts", payload,
                         {"Content-Type": "application/json"})
            staged = json.loads(conn.getresponse().read())
            self.assertEqual(staged["result"]["accepted"], 12)

            payload = json.dumps({"shelf": data.SHELF, "language": "en",
                                  "edition": data.EN_CORRECTED_EDITION})
            conn.request("POST", "/v1/actions/enable-caption-language", payload,
                         {"Content-Type": "application/json"})
            enabled = json.loads(conn.getresponse().read())
            self.assertEqual(enabled["result"]["changed"], True)

            status, body = get(f"/v1/caption-languages/en?shelf={data.SHELF}")
            self.assertEqual(status, 200)
            self.assertEqual(body["edition"], data.EN_CORRECTED_EDITION)
            self.assertTrue(body["activated"])
        finally:
            server.shutdown()
            server.server_close()
            thread.join(2)

    @unittest.skipUnless(FIXTURE.exists(), "language-rollout scenario fixture not generated")
    def test_generated_language_rollout_scenario_passes_cli_demo(self):
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as directory:
            db_path = Path(directory) / "language-rollout.sqlite3"
            completed = subprocess.run(
                [sys.executable, "-m", "service", "--db", str(db_path),
                 "demo", "--scenario", str(FIXTURE)],
                check=False, capture_output=True, text=True, timeout=30)
            self.assertEqual(completed.returncode, 0, completed.stderr)
            report = json.loads(completed.stdout)
            self.assertEqual(report["passed"], len(report["steps"]))


class RosterDiscoveryTests(EvidenceCase):
    def test_roster_discovered_from_materials_without_explicit_registration(self):
        data.seed_opening(self.app, register=False)
        roster = self.call("list-caption-languages", {"shelf": data.SHELF})
        self.assertEqual(roster["count"], 8)
        self.assertEqual({view["language"] for view in roster["languages"]},
                         set(data.LANGUAGES))
        self.assertEqual(roster["activated_count"], 0)
        self.assertTrue(roster["all_complete"])
        # Alias action reaches the same readback contract.
        alias = self.call("read-caption-languages", {"shelf": data.SHELF})
        self.assertEqual(alias["count"], 8)

    def test_unregistered_custom_locale_can_be_enabled_and_read_back(self):
        # A caller using its own locale code needs no roster pre-registration.
        data.seed_opening(self.app, register=False)
        enabled = self.call("enable-caption-language", {
            "shelf": data.SHELF, "language": "en", "edition": data.OPENING_EDITION})
        self.assertFalse(enabled["changed"])  # already served by the same edition
        view = self.call("show-caption-language",
                         {"shelf": data.SHELF, "language": "En"})
        self.assertEqual(view["language"], "en")
        self.assertTrue(view["activated"])
