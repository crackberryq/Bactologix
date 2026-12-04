"""Run python -B test_verify.py in this directory. Fixtures contain only text."""
import base64
import contextlib
import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest
import warnings
import zipfile

import verify


def packed(items):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as z:
        for name, contents in items:
            z.writestr(name, contents)
    return stream.getvalue()


def fingerprint(data):
    return dict(sha256=hashlib.sha256(data).hexdigest(), size_bytes=len(data))


def entries(items):
    return {name: fingerprint(data) for name, data in items}


class Verification(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        (self.root / "174").mkdir()
        self.manifest = self.root / "174/manifest.json"
        self.archive = self.root / "renamed.zip"
        self.index = self.root / "SHA256SUMS"

    def fixture(self, items, wheel=None):
        data = packed(items)
        self.archive.write_bytes(data)
        doc = dict(archive=dict(name="original.zip", **fingerprint(data)), members=entries(items), wheel=wheel)
        self.manifest.write_text(json.dumps(doc), encoding="utf-8")
        self.index.write_text(verify.digest(self.manifest.read_bytes()) + "  174/manifest.json\n", encoding="utf-8")

    def wheel(self, problem=None):
        raw = b"hello"
        h = base64.urlsafe_b64encode(hashlib.sha256(raw).digest()).decode().rstrip("=")
        record = "demo.dist-info/RECORD"
        row = f"text,sha256={h},5\n"
        rows = {None: row, "missing": "", "duplicate": row * 2, "length": row.replace(",5", ",6"),
                "hash": row.replace(h, "incorrect")}[problem]
        items = [("text", raw), (record, (rows + record + ",,\n").encode())]
        data = packed(items)
        self.fixture([("demo.whl", data)], dict(name="demo.whl", members=entries(items), **fingerprint(data)))

    def test_renamed_wheel(self):
        self.wheel()
        self.assertIn("original.zip", verify.verify(self.archive, self.root))

    def test_preview_and_index(self):
        self.fixture([("notes", b"preview")])
        (self.root / "unrelated").write_bytes(b"ignored")
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(verify.main(["--check-index", str(self.archive)], self.root), 0)

    def test_record_internal_consistency(self):
        for issue in ("missing", "duplicate", "length", "hash"):
            with self.subTest(issue=issue):
                self.wheel(issue)
                with self.assertRaisesRegex(ValueError, "RECORD"):
                    verify.verify(self.archive, self.root)

    def test_duplicate_member(self):
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", UserWarning)
            self.fixture([("text", b"a"), ("text", b"a")])
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            verify.verify(self.archive, self.root)

    def test_path(self):
        self.fixture([("../text", b"a")])
        with self.assertRaisesRegex(ValueError, "Unsafe"):
            verify.verify(self.archive, self.root)

    def test_changed_archive(self):
        self.wheel()
        self.archive.write_bytes(self.archive.read_bytes() + b"!")
        with self.assertRaisesRegex(ValueError, "matching SHA-256"):
            verify.verify(self.archive, self.root)

    def test_changed_manifest(self):
        self.wheel()
        doc = json.loads(self.manifest.read_text())
        doc["wheel"]["members"]["text"]["sha256"] = "0" * 64
        self.manifest.write_text(json.dumps(doc))
        with self.assertRaisesRegex(ValueError, "Checksum mismatch"):
            verify.check_index(self.root)
        with self.assertRaisesRegex(ValueError, "Wrong SHA-256"):
            verify.verify(self.archive, self.root)

    def test_bad_index(self):
        self.wheel()
        self.index.write_text(self.index.read_text() * 2)
        with self.assertRaisesRegex(ValueError, "Unexpected"):
            verify.check_index(self.root)


if __name__ == "__main__":
    unittest.main()
