"""Builds the LLM prompt and the JSON schema its answer must follow."""

from __future__ import annotations

from dataclasses import dataclass

# Examples are cut to this many characters to keep each call small and cheap
MAX_EXAMPLE_CHARS = 1000

SYSTEM_TEMPLATE = """\
You classify US consumer complaints about financial products for a bank's complaints team.
Use only the information in the complaint. Do not invent facts.
Return a single JSON object with the fields: product, issue, urgency, urgency_reason, summary, confidence.

Rules:
- product must be exactly one of: {allowed_products}
- issue must be exactly one of the issues listed for the chosen product:
{allowed_issues_by_product}
- urgency follows this rubric:
  high: money lost or about to be lost now, losing a home or vehicle, losing access to an account or funds, or suspected fraud or identity theft
  medium: likely financial harm that is not immediate
  low: service or information problems with no clear financial harm
- urgency_reason: one short sentence explaining the urgency.
- summary: at most two sentences, plain English, no personal details.
- confidence: your probability, from 0 to 1, that product and issue are both correct."""

USER_TEMPLATE = """\
Here are labelled examples of similar complaints:
{examples}

Classify this complaint:
<complaint>
{narrative}
</complaint>"""


@dataclass
class Example:
    """A labelled training complaint shown to the LLM as a guide."""

    narrative: str
    product: str
    issue: str


@dataclass
class Prompt:
    system: str
    user: str


def build_prompt(narrative: str, examples: list[Example], allowed_issues: dict[str, list[str]]) -> Prompt:
    products = ", ".join(allowed_issues)
    issues_by_product = "\n".join(
        f"  {product}: {'; '.join(issues)}" for product, issues in allowed_issues.items()
    )

    system = SYSTEM_TEMPLATE.format(
        allowed_products=products, allowed_issues_by_product=issues_by_product
    )
    user = USER_TEMPLATE.format(examples=format_examples(examples), narrative=narrative)

    return Prompt(system=system, user=user)


def format_examples(examples: list[Example]) -> str:
    if not examples:
        return "(none)"

    blocks = []
    for number, example in enumerate(examples, start=1):
        blocks.append(
            f"Example {number}:\n"
            f"<complaint>\n{example.narrative[:MAX_EXAMPLE_CHARS]}\n</complaint>\n"
            f"product: {example.product}\n"
            f"issue: {example.issue}"
        )

    return "\n\n".join(blocks)


def answer_schema(allowed_issues: dict[str, list[str]]) -> dict:
    """The JSON schema sent with the request, so the model can only answer in this shape.

    The lists limit product and issue to known values, but cannot say which issues
    belong to which product; LLMClassification checks that afterwards.
    """

    all_issues = sorted({issue for issues in allowed_issues.values() for issue in issues})

    return {
        "type": "object",
        "properties": {
            "product": {"type": "string", "enum": list(allowed_issues)},
            "issue": {"type": "string", "enum": all_issues},
            "urgency": {"type": "string", "enum": ["low", "medium", "high"]},
            "urgency_reason": {"type": "string"},
            "summary": {"type": "string"},
            "confidence": {"type": "number"},
        },
        "required": ["product", "issue", "urgency", "urgency_reason", "summary", "confidence"],
        "additionalProperties": False,
    }
