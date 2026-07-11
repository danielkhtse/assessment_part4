# Multi-Model Trust Orchestration Blueprint

## Scope and Goal

This blueprint answers the assessment requirement for multi-model trust orchestration:

- route one prompt to two or more models,
- show where model outputs agree and disagree,
- attach a source or citation to each claim,
- validate the structured output before display,
- include an evaluation that measures disagreement detection or citation correctness.

For the assignment prototype, mocked or replayed model outputs are sufficient. The design should still mirror a production architecture so the same pipeline can later be connected to live model calls.

The design goal is to make model disagreement visible, make evidence traceable at the claim level, and prevent malformed or unsupported structured output from reaching the user.

---

## 1. End-to-End Architecture

### Core Request Path

1. User request enters the orchestration API.
2. A task classifier assigns:
    - task type,
    - risk tier,
    - source requirements,
    - output contract,
    - evaluation policy.
3. The prompt is sent to two or more candidate models in parallel.
4. Each model response is normalized into a common claim schema.
5. A citation linker attaches supporting sources to each extracted claim.
6. A claim comparator aligns semantically equivalent claims across models.
7. A disagreement analyzer labels claims as:
    - `agreed`,
    - `partially_agreed`,
    - `conflicted`,
    - `unique_to_model`,
    - `unsupported`.
8. A structured validator checks the final merged JSON against schema and business rules.
9. The UI renders the merged result only if validation passes.
10. The orchestration record, claim comparisons, citations, and eval metadata are logged for replay and tuning.

### Logical Components

- `Request Classifier`: maps prompts to routing and evidence policies.
- `Model Fan-Out Router`: sends the same prompt to two or more models.
- `Model Adapters`: convert raw model responses into a shared intermediate form.
- `Claim Extractor`: splits each answer into atomic claims.
- `Citation Linker`: maps claims to source snippets, document spans, or retrieval chunks.
- `Claim Comparator`: matches equivalent claims across models.
- `Disagreement Analyzer`: labels agreement and conflict status.
- `Structured Output Validator`: enforces schema, enums, nullability, and evidence requirements.
- `Presentation Builder`: prepares the final trust-aware JSON for display.
- `Evaluation Harness`: scores disagreement detection and citation correctness.

### High-Level Decision Flow

```mermaid
flowchart TD
    A[User Request] --> B[Task Classifier]
    B --> C1[Model A]
    B --> C2[Model B]
    B --> C3[Optional Model C]
    C1 --> D[Normalize to Claims]
    C2 --> D
    C3 --> D
    D --> E[Attach Citations]
    E --> F[Compare Claims Across Models]
    F --> G[Label Agreement or Disagreement]
    G --> H[Validate Structured Output]
    H -->|Pass| I[Render Trust View]
    H -->|Fail| J[Block or Repair]
```

---

## 2. Output Contract and Structured Schema

The final response must be machine-validated before display. That means every rendered value must fit a shared schema regardless of which model produced it.

### Required Top-Level Structure

```yaml
task_type: grounded_multi_model_answer
request_id: string
models:
    - model_id: string
      raw_answer: string
claims:
    - claim_id: string
      text: string
      canonical_form: string
      status: agreed|partially_agreed|conflicted|unique_to_model|unsupported
      supported_by_models: [string]
      contradicted_by_models: [string]
      citations:
          - source_id: string
            snippet: string
            locator: string
            support_level: full|partial|none
confidence: number
display_ready: boolean
validation_errors: [string]
```

### Validation Rules

- `claims` must be non-empty for tasks that require factual output.
- Every claim must have a stable `claim_id`.
- Every claim must have at least one citation unless the claim is explicitly marked `unsupported`.
- `status` must be one of the allowed enums.
- `supported_by_models` and `contradicted_by_models` must reference declared model IDs.
- `confidence` must be in the range $[0, 1]$.
- `display_ready` can be `true` only when schema validation passes and all blocking rules are satisfied.

### Typed Validation Example

```ts
import { z } from "zod";

const CitationSchema = z.object({
	source_id: z.string().min(1),
	snippet: z.string().min(1),
	locator: z.string().min(1),
	support_level: z.enum(["full", "partial", "none"]),
});

const ClaimSchema = z.object({
	claim_id: z.string().min(1),
	text: z.string().min(1),
	canonical_form: z.string().min(1),
	status: z.enum([
		"agreed",
		"partially_agreed",
		"conflicted",
		"unique_to_model",
		"unsupported",
	]),
	supported_by_models: z.array(z.string()),
	contradicted_by_models: z.array(z.string()),
	citations: z.array(CitationSchema),
});

const TrustResponseSchema = z.object({
	task_type: z.literal("grounded_multi_model_answer"),
	request_id: z.string().min(1),
	models: z.array(
		z.object({
			model_id: z.string().min(1),
			raw_answer: z.string().min(1),
		}),
	),
	claims: z.array(ClaimSchema).min(1),
	confidence: z.number().min(0).max(1),
	display_ready: z.boolean(),
	validation_errors: z.array(z.string()),
});
```

### Deterministic Validation Policy

- Fail closed when JSON parsing fails.
- Fail closed when any claim is missing required fields.
- Fail closed when a displayed claim has no citation.
- Allow `unsupported` claims only if they are visibly labeled and excluded from trusted summary totals.

---

## 3. Multi-Model Routing Strategy

The orchestration layer must intentionally route one prompt to multiple models rather than using fallback-only routing.

### Assignment Prototype Strategy

- Use mocked or replayed outputs from `Model A` and `Model B`.
- Optionally include `Model C` as a tie-breaker for ambiguous tasks.
- Keep the source packet identical across all models.
- Record prompt version and source bundle version so comparisons are reproducible.

### Production Strategy

- Use parallel invocation for selected task classes only.
- Restrict multi-model routing to medium-risk or high-value grounded answers.
- Use cheaper model pairs by default and reserve a stronger third model for adjudication when disagreement is high.

### Example Routing Policy

```yaml
task_type: grounded_multi_model_answer
route_policy:
    min_models: 2
    default_models: [model_a, model_b]
    optional_tiebreak_model: model_c
    use_mocked_outputs_for_assignment: true
comparison_policy:
    compare_at_claim_level: true
    require_citation_per_claim: true
validation_policy:
    block_on_missing_citation: true
    block_on_schema_failure: true
```

---

## 4. Claim Extraction and Normalization

Agreement detection only works if outputs are compared at the claim level instead of as whole paragraphs.

### Claim Extraction Rules

- Split each model answer into atomic factual claims.
- Normalize dates, numbers, units, names, and identifiers.
- Remove stylistic differences that do not change meaning.
- Preserve the original model wording alongside a canonical form.

### Canonical Claim Shape

```ts
type NormalizedClaim = {
	claimId: string;
	modelId: string;
	originalText: string;
	canonicalForm: string;
	claimType: "fact" | "summary" | "recommendation";
	entities: string[];
	valueSpans: string[];
	citations: Citation[];
};
```

### Example with Mocked Outputs

Prompt: "Summarize the policy update and cite the source."

Mocked `Model A` output:

```json
{
	"model_id": "model_a",
	"claims": [
		{
			"text": "The policy waiting period is now 30 days.",
			"citation": "Policy PDF p.4"
		},
		{
			"text": "The update applies to new claims only.",
			"citation": "Policy PDF p.5"
		}
	]
}
```

Mocked `Model B` output:

```json
{
	"model_id": "model_b",
	"claims": [
		{
			"text": "The waiting period was changed to 30 days.",
			"citation": "Policy PDF p.4"
		},
		{
			"text": "The update applies to all open claims.",
			"citation": "Policy PDF p.5"
		}
	]
}
```

In this example, the first claim should align as `agreed`, while the second should align as `conflicted`.

---

## 5. Citation Attachment and Evidence Requirements

Every claim shown to the user must carry a source reference. Evidence is first-class data, not a UI embellishment.

### Citation Requirements

- Each claim must reference one or more source snippets.
- Each citation must include a stable source ID and a human-readable locator.
- The citation should store the exact supporting snippet used for validation.
- If support is only partial, the claim must be labeled accordingly.
- If no support exists, mark the claim `unsupported` and exclude it from trusted conclusions.

### Evidence Record

```ts
type Citation = {
	sourceId: string;
	snippet: string;
	locator: string;
	supportLevel: "full" | "partial" | "none";
	matchedBy: "rule" | "embedding" | "judge";
};
```

### Citation Linking Methods

- Exact string or entity match for obvious claims.
- Dense retrieval or semantic similarity for paraphrased claims.
- Small judge verification when multiple candidate snippets are plausible.

---

## 6. Agreement and Disagreement Detection

The comparison stage should determine how model claims relate to each other and make that visible in the structured output.

### Comparison Logic

1. Group claims by semantic similarity and shared entities.
2. Compare normalized values, dates, quantities, and qualifiers.
3. Label the group outcome:
    - `agreed`: same meaning and same factual values,
    - `partially_agreed`: same topic but one answer is weaker or less specific,
    - `conflicted`: same topic but incompatible values or qualifiers,
    - `unique_to_model`: only one model made the claim,
    - `unsupported`: claim lacks source support.

### Example Comparison Function

```ts
function compareClaims(claims: NormalizedClaim[]): ComparedClaim[] {
	const groups = clusterSemanticallyEquivalentClaims(claims);

	return groups.map((group) => {
		const sameValue = allValuesEquivalent(group);
		const allSupported = group.every((claim) =>
			claim.citations.some(
				(citation) => citation.supportLevel !== "none",
			),
		);

		if (!allSupported) {
			return buildComparedClaim(group, "unsupported");
		}
		if (sameValue) {
			return buildComparedClaim(group, "agreed");
		}
		if (overlappingTopicButDifferentValue(group)) {
			return buildComparedClaim(group, "conflicted");
		}
		return buildComparedClaim(group, "unique_to_model");
	});
}
```

### UI-Oriented Output

The rendered trust view should expose:

- the claim text,
- which models support it,
- which models disagree,
- the citation attached to each claim,
- whether the claim is safe to trust.

---

## 7. Structured Validation Before Display

Validation happens after merging and before rendering. The display layer must never receive unvalidated trust data.

### Blocking Validation Rules

- invalid JSON,
- missing required top-level keys,
- claim without `status`,
- claim without citation when displayed as trusted,
- reference to unknown model ID,
- malformed locator or empty source snippet,
- confidence outside valid bounds.

### Validation Outcome Types

- `display_ok`: safe to render.
- `display_with_warnings`: render but visibly mark unsupported or low-confidence claims.
- `repair_required`: run one bounded normalization or citation repair pass.
- `block_display`: do not show trust summary until data is fixed.

### Validation Pseudocode

```ts
function validateForDisplay(payload: unknown): ValidationOutcome {
	const parsed = TrustResponseSchema.safeParse(payload);
	if (!parsed.success) {
		return { action: "block_display", reason: "schema_failure" };
	}

	for (const claim of parsed.data.claims) {
		const hasSupportedCitation = claim.citations.some(
			(citation) => citation.support_level !== "none",
		);

		if (claim.status !== "unsupported" && !hasSupportedCitation) {
			return {
				action: "block_display",
				reason: `missing_supported_citation:${claim.claim_id}`,
			};
		}
	}

	return { action: "display_ok" };
}
```

---

## 8. Evaluation Plan

The assessment explicitly asks for an eval. The cleanest approach is to evaluate both disagreement detection and citation correctness on mocked or replayed outputs with human-labeled ground truth.

### Evaluation Dataset

Build a compact benchmark with:

- one prompt,
- two or more mocked model outputs,
- source documents or source snippets,
- gold claim alignments,
- gold agreement labels,
- gold citation links.

Each example should label whether claims are:

- agreed,
- conflicted,
- unique,
- unsupported.

Each example should also label whether the attached citation is:

- correct,
- partially correct,
- incorrect,
- missing.

### Primary Metrics

- `disagreement_detection_accuracy`: fraction of claim groups with correct agreement label.
- `conflict_precision`: among predicted conflicts, how many are real conflicts.
- `conflict_recall`: among real conflicts, how many were found.
- `citation_correctness_rate`: fraction of claims whose citation matches the gold source.
- `supported_claim_precision`: among claims marked supported, how many truly have evidence.
- `schema_pass_rate`: fraction of outputs that validate before display.

### Example Metric Definitions

```ts
function disagreementAccuracy(items: EvalItem[]): number {
	const correct = items.filter(
		(item) => item.predictedLabel === item.goldLabel,
	).length;
	return correct / Math.max(items.length, 1);
}

function citationCorrectnessRate(items: EvalItem[]): number {
	const correct = items.filter(
		(item) => item.predictedCitationId === item.goldCitationId,
	).length;
	return correct / Math.max(items.length, 1);
}
```

### Minimum Assignment Eval

For an assignment-sized prototype, use:

- 10 to 20 prompts,
- 2 mocked model outputs per prompt,
- 3 to 8 labeled claims per prompt,
- human-written gold labels for agreement and citation correctness.

That is enough to demonstrate a real evaluation methodology without needing production-scale data.

---

## 9. Implementation Plan

### Phase 1: Define Contracts

1. Define the final JSON schema for merged trust output.
2. Define the claim schema and citation schema.
3. Define allowed agreement-status enums and validation rules.

### Phase 2: Create Mocked Multi-Model Inputs

1. Prepare source snippets for each prompt.
2. Prepare mocked outputs from `Model A` and `Model B`.
3. Optionally add `Model C` for tie-break examples.

### Phase 3: Build Comparison Pipeline

1. Normalize model outputs into atomic claims.
2. Attach citations to each claim.
3. Compare claims across models.
4. Produce merged trust JSON.

### Phase 4: Add Validation

1. Validate merged JSON against schema.
2. Enforce evidence requirements for displayed claims.
3. Block or flag outputs that fail trust rules.

### Phase 5: Add Evaluation

1. Label gold agreement outcomes.
2. Label gold citation mappings.
3. Compute disagreement and citation metrics.
4. Report failure cases and likely causes.

---

## 10. Deliverable Summary

To satisfy the assessment question, the delivered plan must show all of the following:

- one prompt routed to two or more models,
- a normalized claim-level representation of each model output,
- visible agreement and disagreement labels,
- a citation attached to each claim,
- deterministic validation of the structured output before display,
- an evaluation that measures disagreement detection or citation correctness.

For the assignment, mocked outputs are enough as long as the comparison, citation, validation, and evaluation logic are explicit and testable.
