import shutil
import tempfile
from pathlib import Path
import unittest

from guard_proof import ESTATE, REPORT_HEADER, V1, V2_BODY, drop, rehearse, reports, run


class GuardedBatchTests(unittest.TestCase):
    def test_registry_replay_and_idempotency(self):
        with tempfile.TemporaryDirectory() as directory:
            self.assertIn("PASS reconciliation", rehearse(Path(directory)))

    def test_failed_batch_blocks_publication_until_corrected_drop(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            upload = root / "sftp-drop" / "upload"
            upload.mkdir(parents=True)
            layouts = ESTATE / "layouts"
            bad = {
                "width": (drop(V2_BODY), "record width 69 != 65"),
                "unknown": (drop(V1, " LAYOUT=NO_SUCH_LAYOUT"), "unknown header layout"),
                "date": (drop(V1.replace("20260228", "20260231")), "invalid calendar date"),
                "amount": (drop(V1.replace("000000001050", "-00000001050")), "invalid unsigned amount"),
                "currency": (drop(V1.replace("USD", "XXX")), "unknown currency or record type"),
                "type": (drop(V1[:-2] + "99"), "unknown currency or record type"),
                "count": (drop(V1, count=2), "trailer count 2 != body count 1"),
            }
            names = {key: f"CUSTBILL_{key}.dat" for key in bad}
            (upload / "CUSTBILL_BASE.dat").write_bytes(drop(V1))
            run(root, layouts, 0)
            csv, xls = reports(root / "reports")
            last_good = csv.read_bytes()
            for key, (payload, _) in bad.items():
                (upload / names[key]).write_bytes(payload)
            (upload / "CUSTBILL_VALID.dat").write_bytes(drop(V1, " VERSION=CBCUST01"))
            result = run(root, layouts, 1)
            for key, (payload, reason) in bad.items():
                with self.subTest(key=key):
                    self.assertIn(reason, result.stderr)
                    self.assertEqual((root / "quarantine" / names[key]).read_bytes(), payload)
            self.assertFalse((root / "parsed" / "CUSTBILL_VALID.psv").exists())
            self.assertEqual(csv.read_bytes(), last_good)
            self.assertEqual(xls.read_bytes(), last_good)

            for name in names.values():
                (upload / name).write_bytes(drop(V1, " LAYOUT=CBCUST01"))
            run(root, layouts, 0)
            csv, xls = reports(root / "reports")
            self.assertEqual(csv.read_bytes(), REPORT_HEADER + b"USD,INVOICE,9,94.50\n")
            self.assertEqual(csv.read_bytes(), xls.read_bytes())
            self.assertEqual(list((root / "quarantine").glob("*.dat")), [])
            self.assertEqual(len(list((root / "incoming").glob("*.dat.done"))), 9)

    def test_same_width_layout_requires_disambiguation(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            layouts = root / "layouts"
            shutil.copytree(ESTATE / "layouts", layouts)
            shutil.copyfile(layouts / "CBCUST01.json", layouts / "CBCUST02.json")
            incoming = root / "incoming"
            incoming.mkdir()
            (incoming / "CUSTBILL_UNVERSIONED.dat").write_bytes(drop(V1))
            result = run(root, layouts, 1)
            self.assertIn("unversioned records also match CBCUST02", result.stderr)
            self.assertEqual(list((root / "reports").glob("*.csv")), [])

    def test_empty_drop_requires_explicit_layout(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            incoming = root / "incoming"
            incoming.mkdir()
            path = incoming / "CUSTBILL_EMPTY.dat"
            path.write_bytes(b"HDR CUSTBILL EXTRACT\nTRL0000000000\n")
            result = run(root, ESTATE / "layouts", 1)
            self.assertIn("empty drop requires an explicit header layout", result.stderr)
            path.write_bytes(b"HDR CUSTBILL EXTRACT LAYOUT=CBCUST01\nTRL0000000000\n")
            run(root, ESTATE / "layouts", 0)
            csv, xls = reports(root / "reports")
            self.assertEqual(csv.read_bytes(), REPORT_HEADER)
            self.assertEqual(xls.read_bytes(), REPORT_HEADER)

    def test_cutover_revalidates_legacy_sources_without_trusting_psv(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            parsed = root / "parsed"
            parsed.mkdir()
            (parsed / "CUSTBILL_LEGACY.psv").write_text("unverified legacy data\n")
            result = run(root, ESTATE / "layouts", 1)
            self.assertIn("no source drop to verify existing PSV", result.stderr)
            incoming = root / "incoming"
            incoming.mkdir()
            (incoming / "CUSTBILL_LEGACY.dat.done").write_bytes(drop(V1))
            run(root, ESTATE / "layouts", 0)
            csv, _ = reports(root / "reports")
            self.assertEqual(csv.read_bytes(), REPORT_HEADER + b"USD,INVOICE,1,10.50\n")
