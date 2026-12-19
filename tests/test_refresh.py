"""Durable observation, eligibility proof and feed continuation boundaries."""
import json
import os
import sqlite3
import unittest
from unittest.mock import patch

import test_portals
import test_workflow
from test_workflow import jobs, ledger, workflow, sourcing, campus


class Refresh(unittest.TestCase):
    setUp = test_workflow.Journal.setUp
    fake_grant = test_workflow.Journal.fake_grant
    related = test_workflow.Journal.related

    def test_multi_candidate_link_and_code_conflict_preserves_history(self):
        key = self.fake_grant()
        other = self.related()
        workflow.protect(self.db, other)
        prior = tuple(workflow.one(self.db, other))
        with self.db:
            stats = jobs.ingest(self.db, [dict(self.item, job_code="HIST-A")])
        self.assertEqual(stats["invalid"], 1)
        self.assertFalse(workflow.permissions(self.db))
        with self.assertRaises(ValueError):
            workflow.ready(self.db, self.jid, key)
        for i, expected in [(other, "HIST-A"), (self.jid, self.item["job_code"])]:
            current = jobs.get(self.db, i)
            self.assertEqual(current["job_code"], expected)
            self.assertEqual(len(current["conflicts"]), 1)
        self.assertEqual(tuple(workflow.one(self.db, other)), prior)
        self.assertEqual(workflow.preview(self.db, other)["state"], "external")
        self.assertNotIn("conflicts", jobs.get(self.db, 1))

    def test_filtered_change_on_another_connection_freezes_without_reauthorization(self):
        key = self.fake_grant()
        db = ledger.connect(self.root)
        self.addCleanup(db.close)
        with db:
            jobs.ingest(db, [dict(self.item, url="not a url"), self.item])
        self.assertTrue(workflow.ready(self.db, self.jid, key))
        changed = dict(self.item, company="另一家虚构单位")
        with db:
            result = jobs.search(db, {"pages": [[changed]], "filters": {"keyword": "排除本条"}})
            jobs.ingest(db, [self.item])
        self.assertEqual(result["filtered"], 1)
        self.assertFalse(workflow.permissions(self.db))
        self.assertEqual(workflow.preview(self.db, self.jid)["state"], "review")
        self.assertIsNone(workflow.one(self.db, self.jid))

    def test_unreviewed_import_cannot_authorize_and_evidence_expires(self):
        key = self.fake_grant(reviewed=False)
        workflow.revoke(self.db)
        with self.assertRaisesRegex(ValueError, "official"):
            campus.dispatch(campus.parser().parse_args(["authorize", str(self.jid), key]), self.root, self.db)
        fields = {k: self.item[k] for k in ("title", "company", "city", "job_code", "jd", "requirements")}
        fields["open"] = True
        text = " ".join(fields[k] for k in ("title", "company", "city", "job_code", "jd"))
        proof = sourcing.inspect_text(self.db, self.jid, self.item["url"], text, "user_text")["evidence"]
        sourcing.resolve(self.db, self.jid, proof, fields)
        job = jobs.get(self.db, self.jid)
        workflow.check_notice(job)
        with self.assertRaises(ValueError):
            workflow.check_notice({k: v for k, v in job.items() if k != "open"})
        key = workflow.preview(self.db, self.jid, self.form)["preview"]
        workflow.ready(self.db, self.jid, key)
        with patch.object(ledger, "stamp", return_value=ledger.stamp()+86401), self.assertRaises(ValueError):
            workflow.ready(self.db, self.jid, key)
        self.assertFalse(workflow.permissions(self.db))


class Feeds(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        jobs.init(self.db)
        self.addCleanup(self.db.close)
        self.a, self.b, _ = ledger.read(ledger.ASSETS/"jobs.json")
        self.src = {"url": "https://feed.example.org/jobs?page={page}"}

    @patch.object(jobs.time, "sleep")
    def test_json_repeat_survives_restart_and_ends_normally(self, sleep):
        with patch.object(jobs, "_page", side_effect=[[self.a], [self.a], [self.b], []]) as page:
            first = jobs.search(self.db, self.src, 2, checkpoint=self.db.commit)
            self.assertFalse(first["exhausted"])
            self.assertEqual(first["next_page"], 3)
            rest = jobs.search(self.db, self.src, 2)
            self.assertEqual([c.args[1] for c in page.call_args_list], [1, 2, 3, 4])
            self.assertTrue(rest["complete"])
            self.assertEqual(len(jobs.all_jobs(self.db)), 2)

    @patch.object(jobs.time, "sleep")
    def test_explicit_metadata_even_with_empty_intermediate_page(self, sleep):
        src = dict(self.src, items_path="data.jobs", interval_seconds=3)
        with patch.object(jobs, "_read", side_effect=[
             json.dumps({"data": {"jobs": rows, "hasMore": more}})
             for rows, more in (([], True), ([self.a], True), ([self.a], False))]) as read:
            result = jobs.search(self.db, src, 8)
            self.assertEqual((read.call_count, result["duplicates"]), (3, 1))
            sleep.assert_called_with(3)
            self.assertTrue(result["complete"])
            self.assertEqual(result["next_page"], 1)

    @patch.object(jobs.time, "sleep")
    def test_stuck_source_has_durable_bound(self, sleep):
        with patch.object(jobs, "_read", return_value=json.dumps([self.a])) as read:
            for _ in range(6):
                result = jobs.search(self.db, self.src, 1)
            self.assertEqual(read.call_count, 4)
            self.assertEqual(result["error"], "PaginationStalled")
            self.assertFalse(result["complete"] or result["exhausted"])
            self.assertEqual(result["next_page"], 5)
            self.assertEqual(len(jobs.all_jobs(self.db)), 1)
            read.return_value = json.dumps([self.b])
            result = jobs.search(self.db, dict(self.src, resume_stalled=True))
            self.assertEqual(result["added"], 1)
            self.assertEqual(read.call_args.args[0], self.src["url"].replace("{page}", "5"))


@unittest.skipUnless(os.environ.get("CAMPUS_TEST_BROWSER"), "optional isolated browser")
class FinalReview(test_portals.SyntheticPortals):
    def test_new_employer_on_same_link_during_confirmation(self):
        db, root, jid, ui = self.grant_fixture()
        def refresh(*args):
            other = ledger.connect(root)
            try:
                with other:
                    jobs.ingest(other, [dict(test_portals.JOB, company="另一家虚构单位")])
            finally:
                other.close()
            return True
        ui.confirm.side_effect = refresh
        with self.assertRaises(ValueError):
            workflow.submit(db, root, jid, ui=ui)
        self.assertFalse(workflow.permissions(db) or self.actions or workflow.one(db, jid))
        self.assertEqual(ledger.status(db)["queue"], {"review": 1})


def load_tests(loader, suite, pattern):
    # Reuse the real isolated portal fixture without rerunning inherited tests.
    return unittest.TestSuite([loader.loadTestsFromTestCase(cls) for cls in (Refresh, Feeds)] +
                              [FinalReview("test_new_employer_on_same_link_during_confirmation")])
