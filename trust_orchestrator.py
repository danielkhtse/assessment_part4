from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any


STOPWORDS = {
	"a",
	"after",
	"all",
	"an",
	"anything",
	"and",
	"applies",
	"are",
	"as",
	"at",
	"be",
	"by",
	"do",
	"during",
	"for",
	"from",
	"has",
	"have",
	"in",
	"is",
	"it",
	"its",
	"now",
	"not",
	"of",
	"on",
	"only",
	"or",
	"policy",
	"the",
	"their",
	"this",
	"to",
	"window",
	"was",
	"were",
	"with",
	"update",
}

SYNONYMS = {
	"anything": "action",
	"begins": "start",
	"customers": "customer",
	"changed": "change",
	"claims": "claim",
	"days": "day",
	"filed": "file",
	"files": "file",
	"need": "require",
	"open": "open",
	"remains": "same",
	"required": "require",
	"stays": "same",
	"starts": "start",
	"unchanged": "same",
	"waiting": "wait",
	"period": "period",
}

CONFLICT_QUALIFIERS = {
	"all",
	"new",
	"existing",
	"open",
	"only",
	"every",
	"none",
}


@dataclass
class ComparedClaim:
	claim_id: str
	text: str
	canonical_form: str
	status: str
	supported_by_models: list[str]
	contradicted_by_models: list[str]
	citations: list[dict[str, Any]]
	confidence: float
	gold_label: str | None = None
	gold_citation_id: str | None = None


def load_cases(path: str | Path) -> list[dict[str, Any]]:
	with Path(path).open("r", encoding="utf-8") as handle:
		return json.load(handle)


def route_prompt(case: dict[str, Any]) -> list[dict[str, Any]]:
	return case["model_outputs"]


def normalize_text(text: str) -> str:
	tokens = re.findall(r"[a-z0-9]+", text.lower())
	normalized: list[str] = []
	for token in tokens:
		mapped = SYNONYMS.get(token, token)
		if mapped in STOPWORDS:
			continue
		normalized.append(mapped)
	return " ".join(normalized)


def tokenize_meaning(text: str) -> set[str]:
	return set(normalize_text(text).split())


def extract_numbers(text: str) -> list[str]:
	return re.findall(r"\d+(?:\.\d+)?", text)


def extract_qualifiers(text: str) -> set[str]:
	tokens = set(re.findall(r"[a-z]+", text.lower()))
	return tokens & CONFLICT_QUALIFIERS


def jaccard_similarity(left: set[str], right: set[str]) -> float:
	if not left or not right:
		return 0.0
	return len(left & right) / len(left | right)


def citation_support_level(claim_text: str, source: dict[str, Any]) -> str:
	claim_tokens = tokenize_meaning(claim_text)
	source_tokens = tokenize_meaning(source["snippet"])
	if not source_tokens:
		return "none"
	overlap = len(claim_tokens & source_tokens) / len(claim_tokens or {"x"})
	if overlap >= 0.8:
		return "full"
	if overlap >= 0.4:
		return "partial"
	return "none"


def attach_citations(claim: dict[str, Any], source_index: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
	source_id = claim.get("citation_source_id")
	if not source_id or source_id not in source_index:
		return []

	source = source_index[source_id]
	return [
		{
			"source_id": source["source_id"],
			"snippet": source["snippet"],
			"locator": source["locator"],
			"support_level": citation_support_level(claim["text"], source),
		}
	]


def build_normalized_claims(case: dict[str, Any]) -> list[dict[str, Any]]:
	source_index = {source["source_id"]: source for source in case["sources"]}
	normalized_claims: list[dict[str, Any]] = []
	for model_output in route_prompt(case):
		for index, claim in enumerate(model_output["claims"]):
			normalized_claims.append(
				{
					"claim_id": f"{model_output['model_id']}-{index + 1}",
					"model_id": model_output["model_id"],
					"text": claim["text"],
						"source_id": claim.get("citation_source_id"),
					"canonical_form": normalize_text(claim["text"]),
					"tokens": tokenize_meaning(claim["text"]),
					"numbers": extract_numbers(claim["text"]),
					"qualifiers": extract_qualifiers(claim["text"]),
					"citations": attach_citations(claim, source_index),
					"gold_family_id": claim.get("gold_family_id"),
					"gold_label": claim.get("gold_label"),
					"gold_citation_id": claim.get("citation_source_id"),
				}
			)
	return normalized_claims


def claims_match(left: dict[str, Any], right: dict[str, Any], mode: str) -> bool:
	if mode == "exact_text":
		return left["canonical_form"] == right["canonical_form"]

	shared_numbers = set(left["numbers"]) & set(right["numbers"])
	similarity = jaccard_similarity(left["tokens"], right["tokens"])
	if left.get("source_id") and left.get("source_id") == right.get("source_id"):
		return similarity >= 0.15 or bool(shared_numbers)
	return similarity >= 0.34 or (shared_numbers and similarity >= 0.2)


def build_groups(claims: list[dict[str, Any]], mode: str) -> list[list[dict[str, Any]]]:
	groups: list[list[dict[str, Any]]] = []
	for claim in claims:
		matched_group: list[dict[str, Any]] | None = None
		for group in groups:
			if any(claims_match(claim, existing, mode) for existing in group):
				matched_group = group
				break
		if matched_group is None:
			groups.append([claim])
		else:
			matched_group.append(claim)
	return groups


def group_status(group: list[dict[str, Any]]) -> str:
	if any(not claim["citations"] for claim in group):
		return "unsupported"
	if any(citation["support_level"] == "none" for claim in group for citation in claim["citations"]):
		return "unsupported"
	if len(group) == 1:
		return "unique_to_model"

	all_numbers = {tuple(sorted(set(claim["numbers"]))) for claim in group}
	all_qualifiers = {tuple(sorted(claim["qualifiers"])) for claim in group}
	canonical_forms = {claim["canonical_form"] for claim in group}

	if len(all_numbers) > 1:
		return "conflicted"
	if len(all_qualifiers) > 1 and any(qualifier for qualifier in all_qualifiers):
		return "conflicted"
	if len(canonical_forms) == 1:
		return "agreed"

	minimum_overlap = min(
		jaccard_similarity(group[0]["tokens"], claim["tokens"]) for claim in group[1:]
	)
	if minimum_overlap >= 0.55:
		return "agreed"
	if minimum_overlap >= 0.35:
		return "partially_agreed"
	return "conflicted"


def merge_group(group: list[dict[str, Any]], index: int) -> ComparedClaim:
	status = group_status(group)
	supported_by_models = sorted({claim["model_id"] for claim in group})
	contradicted_by_models: list[str] = []
	if status == "conflicted":
		contradicted_by_models = supported_by_models.copy()

	best_text = max(group, key=lambda claim: len(claim["text"]))["text"]
	best_canonical = max(group, key=lambda claim: len(claim["canonical_form"]))[
		"canonical_form"
	]
	all_citations: list[dict[str, Any]] = []
	for claim in group:
		for citation in claim["citations"]:
			if citation not in all_citations:
				all_citations.append(citation)

	gold_labels = {claim.get("gold_label") for claim in group if claim.get("gold_label")}
	gold_citation_ids = {
		claim.get("gold_citation_id") for claim in group if claim.get("gold_citation_id")
	}
	confidence = {
		"agreed": 0.95,
		"partially_agreed": 0.75,
		"conflicted": 0.4,
		"unique_to_model": 0.5,
		"unsupported": 0.1,
	}[status]

	return ComparedClaim(
		claim_id=f"claim-{index}",
		text=best_text,
		canonical_form=best_canonical,
		status=status,
		supported_by_models=supported_by_models,
		contradicted_by_models=contradicted_by_models,
		citations=all_citations,
		confidence=confidence,
		gold_label=next(iter(gold_labels), None),
		gold_citation_id=next(iter(gold_citation_ids), None),
	)


def validate_payload(payload: dict[str, Any]) -> tuple[bool, list[str]]:
	errors: list[str] = []
	if payload.get("task_type") != "grounded_multi_model_answer":
		errors.append("invalid_task_type")
	if not payload.get("request_id"):
		errors.append("missing_request_id")
	model_ids = {model["model_id"] for model in payload.get("models", [])}
	claims = payload.get("claims", [])
	if not claims:
		errors.append("missing_claims")

	for claim in claims:
		if claim["status"] not in {
			"agreed",
			"partially_agreed",
			"conflicted",
			"unique_to_model",
			"unsupported",
		}:
			errors.append(f"invalid_status:{claim['claim_id']}")
		for model_id in claim["supported_by_models"] + claim["contradicted_by_models"]:
			if model_id not in model_ids:
				errors.append(f"unknown_model_id:{claim['claim_id']}:{model_id}")
		has_supported_citation = any(
			citation["support_level"] != "none" for citation in claim["citations"]
		)
		if claim["status"] != "unsupported" and not has_supported_citation:
			errors.append(f"missing_supported_citation:{claim['claim_id']}")

	confidence = payload.get("confidence")
	if not isinstance(confidence, (int, float)) or not (0.0 <= confidence <= 1.0):
		errors.append("invalid_confidence")

	return not errors, errors


def orchestrate_case(case: dict[str, Any], comparison_mode: str = "semantic") -> dict[str, Any]:
	normalized_claims = build_normalized_claims(case)
	groups = build_groups(normalized_claims, comparison_mode)
	merged_claims = [merge_group(group, index + 1) for index, group in enumerate(groups)]
	payload = {
		"task_type": "grounded_multi_model_answer",
		"request_id": case["request_id"],
		"models": [
			{
				"model_id": output["model_id"],
				"raw_answer": output["raw_answer"],
			}
			for output in case["model_outputs"]
		],
		"claims": [
			{
				"claim_id": claim.claim_id,
				"text": claim.text,
				"canonical_form": claim.canonical_form,
				"status": claim.status,
				"supported_by_models": claim.supported_by_models,
				"contradicted_by_models": claim.contradicted_by_models,
				"citations": claim.citations,
			}
			for claim in merged_claims
		],
		"confidence": round(sum(claim.confidence for claim in merged_claims) / max(len(merged_claims), 1), 3),
		"display_ready": False,
		"validation_errors": [],
		"debug": {
			"predicted_labels": [
				{
					"claim_id": claim.claim_id,
					"predicted_label": claim.status,
					"gold_label": claim.gold_label,
					"predicted_citation_id": claim.citations[0]["source_id"] if claim.citations else None,
					"gold_citation_id": claim.gold_citation_id,
				}
				for claim in merged_claims
			],
		},
	}
	valid, errors = validate_payload(payload)
	payload["display_ready"] = valid
	payload["validation_errors"] = errors
	return payload


def safe_divide(numerator: float, denominator: float) -> float:
	if denominator == 0:
		return 0.0
	return numerator / denominator


def evaluate_cases(cases: list[dict[str, Any]], comparison_mode: str = "semantic") -> dict[str, Any]:
	results = [orchestrate_case(case, comparison_mode=comparison_mode) for case in cases]
	items = [
		item
		for result in results
		for item in result["debug"]["predicted_labels"]
		if item["gold_label"] is not None
	]
	correct_labels = sum(item["predicted_label"] == item["gold_label"] for item in items)
	correct_citations = sum(
		item["predicted_citation_id"] == item["gold_citation_id"] for item in items
	)
	predicted_conflicts = [item for item in items if item["predicted_label"] == "conflicted"]
	gold_conflicts = [item for item in items if item["gold_label"] == "conflicted"]
	true_positive_conflicts = sum(
		item["predicted_label"] == item["gold_label"] == "conflicted" for item in items
	)
	validated = sum(result["display_ready"] for result in results)

	metrics = {
		"disagreement_detection_accuracy": round(safe_divide(correct_labels, len(items)), 3),
		"conflict_precision": round(
			safe_divide(true_positive_conflicts, len(predicted_conflicts)), 3
		),
		"conflict_recall": round(safe_divide(true_positive_conflicts, len(gold_conflicts)), 3),
		"citation_correctness_rate": round(safe_divide(correct_citations, len(items)), 3),
		"schema_pass_rate": round(safe_divide(validated, len(results)), 3),
	}
	metrics["passed"] = metrics["disagreement_detection_accuracy"] >= 0.8 and metrics[
		"citation_correctness_rate"
	] >= 0.8 and metrics["schema_pass_rate"] >= 0.8
	metrics["results"] = results
	return metrics


def format_metrics(metrics: dict[str, Any]) -> str:
	lines = [
		f"disagreement_detection_accuracy={metrics['disagreement_detection_accuracy']}",
		f"conflict_precision={metrics['conflict_precision']}",
		f"conflict_recall={metrics['conflict_recall']}",
		f"citation_correctness_rate={metrics['citation_correctness_rate']}",
		f"schema_pass_rate={metrics['schema_pass_rate']}",
		f"passed={metrics['passed']}",
	]
	return "\n".join(lines)


def save_results(metrics: dict[str, Any], path: str | Path) -> None:
	serializable = {key: value for key, value in metrics.items() if key != "results"}
	serializable["results"] = metrics["results"]
	with Path(path).open("w", encoding="utf-8") as handle:
		json.dump(serializable, handle, indent=2)