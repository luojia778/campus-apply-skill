"""Temporary, synthetic data only. Never use an existing database or account secret."""
import importlib.util
from contextlib import closing
import os
from pathlib import Path
import secrets
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

SKILL = Path(__file__).resolve().parents[1] / ".agents" / "skills" / "campus-apply"
sys.path.insert(0, str(SKILL / "scripts"))
import vault

with_crypto = unittest.skipUnless(importlib.util.find_spec("cryptography"), "optional cryptography")


class VaultTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "synthetic.sqlite3"
        self.phrase = secrets.token_urlsafe(24)
        self.db = self.connection()
        self.db.executescript("""
            CREATE TABLE profiles(revision INTEGER PRIMARY KEY, body TEXT NOT NULL);
            CREATE TABLE drafts(hash TEXT PRIMARY KEY, body TEXT NOT NULL);
            CREATE TABLE applications(job_id INTEGER PRIMARY KEY, receipt TEXT);
            CREATE TABLE onboarding(slot INTEGER PRIMARY KEY, body TEXT NOT NULL);
            CREATE TABLE grants(id INTEGER PRIMARY KEY);
            INSERT INTO profiles VALUES(1,'SYNTHETIC_PROFILE');
            INSERT INTO drafts VALUES('sample','SYNTHETIC_DRAFT');
            INSERT INTO applications VALUES(2,'SYNTHETIC_RECEIPT');
            INSERT INTO applications VALUES(3,NULL);
            INSERT INTO onboarding VALUES(1,'SYNTHETIC_ONBOARDING');
            INSERT INTO grants VALUES(1);
        """)
        vault.attach(self.db, ask=lambda _: self.phrase)

    def connection(self):
        db = sqlite3.connect(self.path, factory=vault.Connection)
        db.row_factory = sqlite3.Row
        self.addCleanup(db.close)
        return db

    def test_plain_and_explicit_consent(self):
        self.assertEqual(vault.mode(self.db), "plain")
        self.assertEqual(vault.seal(self.db, "file", "sample"), "sample")
        with self.assertRaises(ValueError):
            vault.enable(self.db, "passphrase")
        with self.assertRaises(ValueError):
            vault.open_text(self.db, "file", vault.PREFIX + "wrong")
        self.assertEqual(self.db.execute("SELECT count(*) FROM grants").fetchone()[0], 1)

    def test_missing_library_and_terminal(self):
        with patch.dict(sys.modules, {"cryptography.hazmat.primitives.ciphers.aead": None}):
            with self.assertRaisesRegex(ValueError, "pip install"):
                vault.enable(self.db, "passphrase", confirmed=True)
        self.assertEqual(vault.mode(self.db), "plain")
        with patch.object(sys, "stdin", None), self.assertRaises(ValueError):
            vault._prompt("")

    @with_crypto
    def test_cancel_and_mismatch(self):
        for values in ([None, None], [self.phrase, secrets.token_urlsafe(24)]):
            vault.attach(self.db, ask=Mock(side_effect=values))
            with self.assertRaises(ValueError) as exc:
                vault.enable(self.db, "passphrase", confirmed=True)
            self.assertNotIn(self.phrase, str(exc.exception))
            self.assertEqual(vault.mode(self.db), "plain")

    @with_crypto
    def test_migrate_and_reopen(self):
        summary = vault.enable(self.db, "passphrase", confirmed=True)
        self.assertEqual(sum(summary["migrated"].values()), 4)
        self.assertEqual(summary["revoked"], 1)
        self.assertNotIn(self.phrase, str(summary))
        raw = self.path.read_bytes()
        self.assertFalse(b"SYNTHETIC_" in raw or self.phrase.encode() in raw)
        with self.assertRaises(ValueError):
            vault.enable(self.db, "passphrase", confirmed=True)
        self.db.close()
        fresh = self.connection()
        ask = Mock(return_value=self.phrase)
        vault.attach(fresh, ask)
        self.assertEqual(vault.mode(fresh), "passphrase")
        ask.assert_not_called()
        for query, label, value in (
            ("SELECT body FROM profiles", "profile:1", "SYNTHETIC_PROFILE"),
            ("SELECT body FROM drafts", "draft:sample", "SYNTHETIC_DRAFT"),
            ("SELECT body FROM onboarding", "onboarding:1", "SYNTHETIC_ONBOARDING"),
            ("SELECT receipt FROM applications WHERE job_id=2", "receipt:2", "SYNTHETIC_RECEIPT"),
        ):
            encoded = fresh.execute(query).fetchone()[0]
            self.assertEqual(vault.open_text(fresh, label, encoded), value)
            with self.assertRaises(ValueError):
                vault.open_text(fresh, label + ":wrong", encoded)
        ask.assert_called_once()
        self.assertIsNone(fresh.execute("SELECT receipt FROM applications WHERE job_id=3").fetchone()[0])

    @with_crypto
    def test_wrong_passphrase_and_tamper(self):
        vault.enable(self.db, "passphrase", confirmed=True)
        sample = "虚构的草稿内容"
        sealed = vault.seal(self.db, "file", sample)
        self.assertNotEqual(sealed, vault.seal(self.db, "file", sample))
        self.assertEqual(vault.open_text(self.db, "file", sealed), sample)
        for invalid in (sealed[:-8], sealed + "*", sample):
            with self.assertRaises(ValueError):
                vault.open_text(self.db, "file", invalid)
        wrong = secrets.token_urlsafe(24)
        vault.attach(self.db, ask=lambda _: wrong)
        with self.assertRaises(ValueError) as exc:
            vault.seal(self.db, "file", sample)
        self.assertNotIn(wrong, str(exc.exception))
        with patch.dict(sys.modules, {"cryptography.hazmat.primitives.ciphers.aead": None}):
            with self.assertRaisesRegex(ValueError, "pip install"):
                vault.open_text(self.db, "file", sealed)

    @with_crypto
    def test_rollback(self):
        self.db.execute("""CREATE TRIGGER interrupted BEFORE UPDATE ON drafts
                           BEGIN SELECT RAISE(ABORT,'simulate interruption'); END""")
        with self.assertRaises(sqlite3.IntegrityError):
            vault.enable(self.db, "passphrase", confirmed=True)
        self.assertEqual(vault.mode(self.db), "plain")
        self.assertEqual(self.db.execute("SELECT body FROM profiles").fetchone()[0], "SYNTHETIC_PROFILE")
        self.assertEqual(self.db.execute("SELECT count(*) FROM grants").fetchone()[0], 1)

    @with_crypto
    def test_stale_client_and_missing_metadata(self):
        stale = self.connection()
        vault.attach(stale)
        vault.enable(self.db, "passphrase", confirmed=True)
        with self.assertRaises(ValueError):
            vault.seal(stale, "file", "unprotected")
        with self.assertRaises(sqlite3.IntegrityError), stale:
            stale.execute("INSERT INTO profiles VALUES(2,'unprotected')")
        self.db.execute("DROP TABLE campus_vault")
        with self.assertRaises(ValueError):
            vault.attach(stale)
        self.db.execute("PRAGMA user_version=0")
        with self.assertRaises(ValueError):
            vault.attach(stale)
        triggers = self.db.execute("SELECT name FROM sqlite_master WHERE type='trigger'").fetchall()
        for (name,) in triggers:
            self.db.execute(f"DROP TRIGGER {name}")
        with self.assertRaises(ValueError):
            vault.attach(stale)

    @with_crypto
    def test_ledger_and_files(self):
        import jobs
        import ledger

        profile = ledger.read(ledger.ASSETS / "profile.json")
        home = self.path.parent / "isolated"
        home.mkdir()
        old_file, new_file = home / "before.json", home / "after.json"
        method = "dpapi" if os.name == "nt" else "passphrase"
        with closing(ledger.connect(home, ask=lambda _: self.phrase)) as db:
            ledger.write_new(old_file, profile, db)
            ledger.confirm(db, profile)
            with db:
                jobs.ingest(db, ledger.read(ledger.ASSETS / "jobs.json"))
                snapshot = {"job": jobs.all_jobs(db)[0], "profile": profile}
                key = ledger.save_snapshot(db, snapshot)
            with ledger.lock(home):
                vault.enable(db, method, confirmed=True)
            ledger.write_new(new_file, ledger.current(db)[1], db)
            self.assertTrue(new_file.read_text(encoding="utf-8").startswith(vault.PREFIX))
            self.assertFalse(profile["email"].encode() in new_file.read_bytes())
            with self.assertRaises(ValueError):
                ledger.read(new_file)
            self.assertEqual(ledger.read(old_file, db), profile)
        with closing(ledger.connect(home, ask=lambda _: self.phrase)) as db:
            self.assertEqual(ledger.status(db)["protection"], method)
            self.assertEqual(ledger.read(new_file, db), profile)
            self.assertEqual(ledger.draft(db, key), snapshot)
            ledger.confirm(db, ledger.read(new_file, db))
            self.assertEqual(ledger.current(db), (2, profile))
        self.assertFalse(profile["email"].encode() in (home / "journal.sqlite3").read_bytes())

    @with_crypto
    @unittest.skipUnless(os.name == "nt", "Windows DPAPI only")
    def test_current_user_dpapi(self):
        vault.enable(self.db, "dpapi", confirmed=True)
        encoded = vault.seal(self.db, "file", "synthetic")
        self.db.close()
        fresh = self.connection()
        ask = Mock()
        vault.attach(fresh, ask)
        self.assertEqual(vault.mode(fresh), "dpapi")
        self.assertEqual(vault.open_text(fresh, "file", encoded), "synthetic")
        ask.assert_not_called()


if __name__ == "__main__":
    unittest.main()
