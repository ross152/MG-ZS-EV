import sqlite3
import tempfile
import unittest
import zipfile
from pathlib import Path

from monitor import estimate
from pid_audit import audit, results
from scan_energy import readonly_database


class Scanlogs(unittest.TestCase):
    def test_full(self):
        for x in (92.3, 92.4):
            self.assertEqual(estimate(x), 100)
        self.assertIsNone(estimate(92.5))

    def test_two_sessions(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'recorded.sqlite'
            db = sqlite3.connect(path)
            db.executescript("""
                CREATE TABLE commands(key INTEGER, command INTEGER, at_us INTEGER, response BLOB);
                CREATE TABLE command_texts(id INTEGER, command TEXT);
                CREATE TABLE sessions(session INTEGER, started REAL);
                INSERT INTO sessions VALUES (1,100),(2,200);
                INSERT INTO command_texts VALUES (1,'22B046');
                INSERT INTO commands VALUES (1<<24,1,250000,X'01'),(2<<24,1,500000,NULL);
            """)
            db.close()
            archive = path.with_suffix('.zip')
            with zipfile.ZipFile(archive, 'w') as z:
                z.write(path, 'sessions.scanlogs/recorded.sqlite')
            with readonly_database(archive) as conn:
                rows = conn.execute('SELECT ZSESSION,ZTIMESTAMP,ZCOMMAND,ZRESPONSE '
                                    'FROM ZCOMMANDRESPONSE ORDER BY Z_PK').fetchall()
                self.assertEqual(rows, [(1,100.25,'22B046',bytes([1])),(2,200.5,'22B046',None)])
                out = results()
                audit([rows[1][1:]], {}, out, 'mixed')
                self.assertEqual(out['mixed','?','22B046']['counts'], {'unstored': 1})
