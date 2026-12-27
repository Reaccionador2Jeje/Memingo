import unittest
from unittest.mock import patch
from memingo.mgoa_cli import main

class MgoaV1CliTests(unittest.TestCase):
    @patch("memingo.mgoa_cli.audit_project")
    def test_audit(self, audit):
        audit.return_value = [{"name":"demo","status":"modified"}]
        self.assertEqual(main(["audit"]),1)
        audit.return_value = [{"name":"demo","status":"ok"}]
        self.assertEqual(main(["audit"]),0)
    @patch("memingo.mgoa_cli.restore_offline",return_value=["demo"])
    def test_restore(self, restore):
        self.assertEqual(main(["restore","--project","demo"]),0)
        restore.assert_called_with("demo")
        self.assertEqual(main(["install","--offline"]),0)
        self.assertEqual(main(["install","demo","--offline"]),1)
