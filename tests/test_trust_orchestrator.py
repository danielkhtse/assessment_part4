from __future__ import annotations

import unittest
from pathlib import Path

from trust_orchestrator import evaluate_cases, load_cases, orchestrate_case


FIXTURE_PATH = Path(__file__).resolve().parent.parent / "fixtures" / "eval_cases.json"


class TrustOrchestratorTests(unittest.TestCase):
	@classmethod
	def setUpClass(cls) -> None:
		cls.cases = load_cases(FIXTURE_PATH)

	def test_reference_eval_passes(self) -> None:
		metrics = evaluate_cases(self.cases)
		self.assertTrue(metrics["passed"])
		self.assertEqual(metrics["disagreement_detection_accuracy"], 1.0)
		self.assertEqual(metrics["citation_correctness_rate"], 1.0)

	def test_bad_change_eval_fails(self) -> None:
		metrics = evaluate_cases(self.cases, comparison_mode="exact_text")
		self.assertFalse(metrics["passed"])
		self.assertLess(metrics["disagreement_detection_accuracy"], 0.8)

	def test_conflict_claim_is_detected(self) -> None:
		result = orchestrate_case(self.cases[0])
		statuses = {claim["status"] for claim in result["claims"]}
		self.assertIn("conflicted", statuses)
		self.assertIn("agreed", statuses)

	def test_all_displayed_claims_have_supported_citations(self) -> None:
		for case in self.cases:
			result = orchestrate_case(case)
			self.assertTrue(result["display_ready"])
			for claim in result["claims"]:
				if claim["status"] == "unsupported":
					continue
				self.assertTrue(
					any(citation["support_level"] != "none" for citation in claim["citations"])
				)


if __name__ == "__main__":
	unittest.main()