"""The prompt that asks the LLM for a complaint's summary and urgency, and the JSON schema of its answer."""

from __future__ import annotations

SYSTEM_PROMPT = """\
You read US consumer complaints about financial products for a bank's complaints team.
Use only the information in the complaint. Do not invent facts.
Return a single JSON object with the fields: urgency, urgency_reason, summary.

Rules:
- urgency follows this rubric:
  high: money lost or about to be lost now, losing a home or vehicle, losing access to an account or funds, or suspected fraud or identity theft
  medium: likely financial harm that is not immediate
  low: service or information problems with no clear financial harm
- urgency_reason: one short sentence explaining the urgency, under 200 characters.
- summary: at most two sentences and under 300 characters, plain English, no personal details."""

USER_TEMPLATE = """\
<complaint>
{narrative}
</complaint>"""

SCHEMA_NAME = "complaint_enrichment"

# Sent with the request, so the model can only answer in this shape
SCHEMA = {
    "type": "object",
    "properties": {
        "urgency": {"type": "string", "enum": ["low", "medium", "high"]},
        "urgency_reason": {"type": "string"},
        "summary": {"type": "string"},
    },
    "required": ["urgency", "urgency_reason", "summary"],
    "additionalProperties": False,
}


def user_prompt(narrative: str) -> str:
    return USER_TEMPLATE.format(narrative=narrative)
