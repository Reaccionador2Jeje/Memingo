import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from memingo.mgoa import audit_project, restore_offline, _package_digest, PackageError, LOCKFILE

class OfflineCacheTests(unittest.TestCase):
    def test_restore_and_audit(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            project = root / "project"
            project.mkdir()
            cache = root / "cache"
            source = cache / "demo" / "1.0.0"
            source.mkdir(parents=True)
            (source / "main.mgo").write_text("spill 1", encoding="utf-8")
            (project / LOCKFILE).write_text(json.dumps({"dependencies":{"demo":{"version":"1.0.0","sha256":_package_digest(source)}}}),encoding="utf-8")
            with patch("memingo.mgoa.cache_root",return_value=cache):
                self.assertEqual(restore_offline(project),["demo"])
                self.assertEqual(audit_project(project)[0]["status"],"ok")
                (project / ".memingo/packages/demo/main.mgo").write_text("spill 2",encoding="utf-8")
                self.assertEqual(audit_project(project)[0]["status"],"modified")
                (source / "main.mgo").write_text("spill 3",encoding="utf-8")
                with self.assertRaises(PackageError):
                    restore_offline(project)
                self.assertEqual(audit_project(project)[0]["status"],"modified")
