"""Builds the LLM prompt and the JSON schema its answer must follow."""

from __future__ import annotations

from dataclasses import dataclass

from pipeline.schemas import ProductIssuePair

# Examples are cut to this many characters to keep each call small and cheap
MAX_EXAMPLE_CHARS = 1000

# Also shown when labelling urgency by hand, so people and the LLM follow the same rules
URGENCY_RUBRIC = """\
  high: money lost or about to be lost now, losing a home or vehicle, losing access to an account or funds, or suspected fraud or identity theft
  medium: likely financial harm that is not immediate
  low: service or information problems with no clear financial harm"""

SYSTEM_TEMPLATE = f"""\
You classify US consumer complaints about financial products for a bank's complaints team.
Use only the information in the complaint. Do not invent facts.
Return a single JSON object with the fields: choice, urgency, urgency_reason, summary, confidence.

Rules:
- choice: the number of the option, from the options listed with the complaint, whose product and issue best match the complaint.
- urgency follows this rubric:
{URGENCY_RUBRIC}
- urgency_reason: one short sentence explaining the urgency.
- summary: at most two sentences, plain English, no personal details.
- confidence: your probability, from 0 to 1, that the chosen option's product and issue are both correct."""

USER_TEMPLATE = """\
Here are labelled examples of similar complaints:
{examples}

Options:
{options}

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


def build_prompt(narrative: str, examples: list[Example], options: list[ProductIssuePair]) -> Prompt:
    """The prompt for one complaint. Options are numbered from 1 in the order given."""

    user = USER_TEMPLATE.format(
        examples=format_examples(examples), options=format_options(options), narrative=narrative
    )

    return Prompt(system=SYSTEM_TEMPLATE, user=user)


def format_options(options: list[ProductIssuePair]) -> str:
    return "\n".join(
        f"{number}. product: {option.product} | issue: {option.issue}"
        for number, option in enumerate(options, start=1)
    )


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


def answer_schema(option_count: int) -> dict:
    """The JSON schema sent with the request, so the model can only answer in this shape.

    choice is limited to the numbers of the options in the prompt.
    """

    return {
        "type": "object",
        "properties": {
            "choice": {"type": "integer", "enum": list(range(1, option_count + 1))},
            "urgency": {"type": "string", "enum": ["low", "medium", "high"]},
            "urgency_reason": {"type": "string"},
            "summary": {"type": "string"},
            "confidence": {"type": "number"},
        },
        "required": ["choice", "urgency", "urgency_reason", "summary", "confidence"],
        "additionalProperties": False,
    }
