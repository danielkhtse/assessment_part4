from __future__ import annotations

import argparse
import sys
from pathlib import Path

from trust_orchestrator import evaluate_cases, format_metrics, load_cases, save_results


def parse_args() -> argparse.Namespace:
	parser = argparse.ArgumentParser(description="Run the multi-model trust eval harness.")
	parser.add_argument(
		"--fixtures",
		default="fixtures/eval_cases.json",
		help="Path to the evaluation fixture file.",
	)
	parser.add_argument(
		"--simulate-bad-change",
		action="store_true",
		help="Use a deliberately broken exact-text comparator to demonstrate the eval failing.",
	)
	parser.add_argument(
		"--write-results",
		default="",
		help="Optional path to write detailed evaluation results as JSON.",
	)
	return parser.parse_args()


def main() -> int:
	args = parse_args()
	mode = "exact_text" if args.simulate_bad_change else "semantic"
	cases = load_cases(Path(args.fixtures))
	metrics = evaluate_cases(cases, comparison_mode=mode)
	print(format_metrics(metrics))
	if args.write_results:
		save_results(metrics, args.write_results)
	return 0 if metrics["passed"] else 1


if __name__ == "__main__":
	sys.exit(main())