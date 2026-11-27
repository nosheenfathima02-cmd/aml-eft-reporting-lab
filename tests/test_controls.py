import datetime as dt, tempfile, unittest
from amllab import controls as c
from amllab.generate import generate

BASE = dict(ref="T1", value_ts="2026-10-05T10:00", direction="OUT", amount="20000.00", currency="CAD",
            ordering_name="Maple Pension Fund 01", ordering_address="100 King St W", ordering_country="CA",
            beneficiary_name="Atlas Securities Ltd", beneficiary_address="1 Market St", beneficiary_country="US",
            ordering_bic="ABCDUS2X", beneficiary_bic="WXYZGB2XXXX", source="PAY-A")


class Rules(unittest.TestCase):
    def test_clean_record_passes(self):
        self.assertEqual(c.validate(BASE, set()), [])

    def test_formatting_errors_are_auto_corrected(self):
        bad = dict(BASE, beneficiary_country="United States", value_ts="05/10/2026T10:00", amount="20,000.00",
                   beneficiary_bic=" wxyzgb2xxxx ")
        self.assertEqual(set(c.validate(bad, set())), {"R03", "R05", "R06", "R07"})
        fixed, changes = c.autocorrect(bad)
        self.assertEqual(c.validate(fixed, set()), [])
        self.assertEqual(len(changes), 4)

    def test_missing_information_goes_to_manual_review(self):
        bad = dict(BASE, beneficiary_name="", ordering_address="")
        fixed, _ = c.autocorrect(bad)
        self.assertEqual(set(c.validate(fixed, set())), {"R02", "R04"})

    def test_duplicate_reference_detected(self):
        self.assertIn("R08", c.validate(BASE, {"T1"}))

    def test_threshold_and_24_hour_rule(self):
        big = dict(BASE, ref="A")
        domestic = dict(BASE, ref="B", beneficiary_country="CA")
        s1 = dict(BASE, ref="C", amount="6000.00", value_ts="2026-10-05T09:00")
        s2 = dict(BASE, ref="D", amount="5000.00", value_ts="2026-10-06T08:00")   # 23h later, total 11,000
        s3 = dict(BASE, ref="E", amount="5000.00", value_ts="2026-10-09T08:00", ordering_name="Other Fund")
        rep = c.reportable([big, domestic, s1, s2, s3])
        self.assertEqual(rep["A"], "single >= 10,000")
        self.assertNotIn("B", rep)                         # domestic: not an international EFT
        self.assertEqual(rep["C"], "24-hour rule aggregate")
        self.assertEqual(rep["D"], "24-hour rule aggregate")
        self.assertNotIn("E", rep)

    def test_listed_name_matching_ignores_order_and_punctuation(self):
        self.assertEqual(c.norm_name("ORANOV, Viktor"), c.norm_name("Viktor Oranov"))
        self.assertEqual(c.norm_name("Blackwater Shell Trading Co."), c.norm_name("Blackwater Shell Trading Co"))


class EndToEnd(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = tempfile.mkdtemp()
        generate(cls.d)
        cls.res = c.run(cls.d)
        cls.m = c.metrics(cls.res)

    def test_reconciliation_finds_feed_gap(self):
        self.assertEqual(self.m["missing_from_feed_recovered"], 44)
        self.assertEqual(self.m["missing_by_cause"], {"CUST-B / sub-ledger FX": 44})

    def test_every_rejection_is_fixed_or_queued(self):
        self.assertEqual(self.m["would_be_rejected"], self.m["auto_corrected"] + self.m["manual_review"])

    def test_planted_patterns_found(self):
        refs = {r for f in self.res["str_flags"] for r in f["refs"]}
        self.assertTrue({"PA900000", "PA900001", "PA990010", "PA990011"} <= refs)
        self.assertEqual({h["ref"] for h in self.res["screening"]}, {"PA990020", "CB990021"})


if __name__ == "__main__":
    unittest.main()
