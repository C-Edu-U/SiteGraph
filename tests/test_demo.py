import hashlib
import subprocess
import sys
import tempfile
import unittest
import zipfile
from collections import Counter
from pathlib import Path

from rdflib import Dataset

from sitegraph.observations import G_DERIVED, SG
from sitegraph.qa import FEATURED, TEMPLATE

ROOT = Path(__file__).resolve().parents[1]
CLI = Path(sys.executable).with_name("sitegraph.exe" if sys.platform == "win32" else "sitegraph")


class DuplexDemo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.work = Path(temp.name)
        with zipfile.ZipFile(ROOT / "examples/duplex.zip") as archive:
            model = archive.read("Duplex.ifc")
        assert hashlib.sha256(model).hexdigest() == "b347a2c8aa8fff6db896a4417a9c50c22ac0ccd7c5cfc22b99b8d29336c606ed"
        (cls.work / "Duplex.ifc").write_bytes(model)
        cls.cli("convert", "Duplex.ifc")
        cls.cli("simulate", "build/planned.ttl")
        cls.graph = Dataset()
        cls.graph.parse(cls.work / "build/sitegraph.trig", format="trig")

    @classmethod
    def cli(cls, *args, check=True):
        return subprocess.run([CLI, *args], cwd=cls.work, capture_output=True, text=True, check=check)

    def test_validation(self):
        self.assertIn("Conforms: True", self.cli("validate", "build/planned.jsonld").stdout)
        invalid = self.cli("validate", "build/planned.ttl", "--demo-broken", check=False)
        self.assertEqual(invalid.returncode, 1)
        self.assertIn("sg:globalId", invalid.stdout)

    def test_statuses(self):
        statuses = Counter(self.graph.graph(G_DERIVED).objects(None, SG.status))
        self.assertEqual(statuses, {SG.Confirmed: 30, SG.Conflicting: 2, SG.Unconfirmed: 50})

    def test_featured_answer(self):
        lines = self.cli("ask", FEATURED, "--offline").stdout.splitlines()[2:]
        rows = [line.split("\t") for line in lines]
        self.assertEqual([(r[0], r[1].split("/")[-1], float(r[4])) for r in rows], [
            ("2O2Fr$t4X7Zf8NOew3FLCm", "obs_052", 0.80),
            ("3Y4YRln2r91vflHcHE5IVI", "obs_076", 0.97),
        ])

    def test_late_cutoff(self):
        query = TEMPLATE.read_text().replace("2026-11-16", "2026-11-26")
        self.assertEqual(list(self.graph.query(query)), [])
