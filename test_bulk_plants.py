import csv
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import bulk_plants as bulk


class BulkTest(unittest.TestCase):
    def test_resume(self):
        def page(session, source, offset):
            end = offset + 1000
            return [{"key": i, "canonicalName": f"Plant {i}"} for i in range(offset, end)], (
                end if end < 100000 else None)

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "test.csv"
            db = sqlite3.connect(str(path.with_suffix(".db")))
            with patch.object(bulk, "fetch", side_effect=page):
                bulk.ingest(db, None, "gbif", 10, 0)
            with patch.object(bulk, "fetch", return_value=([{"key": 10000}, {}], 10002)):
                with self.assertRaises(SystemExit):
                    bulk.ingest(db, None, "gbif", 1, 0)
            self.assertEqual(db.execute("SELECT count(*) FROM plants").fetchone()[0], 10000)
            with patch.object(bulk, "fetch", side_effect=page) as fetch:
                bulk.ingest(db, None, "gbif", 100, 0)
                bulk.ingest(db, None, "gbif", 100, 0)
                self.assertEqual(fetch.call_count, 90)
            bulk.export(db, path)
            db.close()
            with path.open() as stream:
                self.assertEqual(sum(1 for _ in csv.DictReader(stream)), 100000)
