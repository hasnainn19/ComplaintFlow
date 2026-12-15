import { ExternalLink } from "@/components/external-link";
import { API_BASE_URL } from "@/lib/api";

const CFPB_DATABASE = "https://www.consumerfinance.gov/data-research/consumer-complaints/";

const MCP_SERVER_URL = `${API_BASE_URL}/mcp`;

const MCP_EXAMPLE_QUESTIONS = [
  "What is waiting for review, and which of those are urgent?",
  "Show me recent high-urgency complaints and what they are about.",
  "How accurate is the model, and which products does it mix up?",
];

const DISCLAIMERS = [
  "The right answers are the product and issue each consumer picked when filing, so some are wrong or ambiguous, and accuracy is measured against those choices.",
  "Summaries and urgency come from the LLM and are not measured; doing so would need thousands of complaints labelled by hand, which is very time-consuming and was left out of this demo.",
  "The complaints end in July 2026, so the model has not seen anything newer.",
  "It is a demonstration, not a tool for deciding real complaints. Anything sent with Try it appears on this page for everyone.",
];

export function About() {
  return (
    <section id="about" aria-labelledby="about-heading" className="grid gap-10 md:grid-cols-2">
      <div>
        <h2 id="about-heading" className="text-2xl font-semibold tracking-tight">
          About
        </h2>
        <p className="mt-3 leading-relaxed text-foreground/70">
          ComplaintFlow is a personal project showing a complete backend system with machine learning at its core:
          event streaming, workers that recover from failure, a model trained and evaluated on real data, and a person
          in the loop for the cases the model is unsure about.
        </p>
        <p className="mt-3 leading-relaxed text-foreground/70">
          It looks at a real problem for banks and lenders: complaints arrive as free text, and someone has to read
          each one, work out what it is about, route it to the right team and spot the urgent ones in time. Done by
          hand, that is slow and inconsistent. ComplaintFlow automates that first read: it labels each complaint with
          its product and issue, summarises it with an urgency, and a person only reviews the complaints filtered out
          by a low confidence score.
        </p>
        <p className="mt-3 leading-relaxed text-foreground/70">
          The complaints are real, from the Consumer Financial Protection Bureau&apos;s public{" "}
          <ExternalLink href={CFPB_DATABASE} className="underline underline-offset-2 hover:text-foreground">
            Consumer Complaint Database
          </ExternalLink>
          : those received from January to July 2026 that include the consumer&apos;s own account. The CFPB removes
          names and account numbers before publishing, which is why some text shows XXXX.
        </p>
      </div>

      <div className="space-y-10">
        <div>
          <h3 className="text-lg font-semibold">Use it from an AI assistant</h3>
          <p className="mt-3 leading-relaxed text-foreground/70">
            ComplaintFlow also runs an MCP server, so a complaints team could ask the AI assistant they already use
            about the pipeline instead of opening another dashboard. Its tools only read. For example:
          </p>
          <ul className="mt-3 list-disc space-y-2 pl-5 leading-relaxed text-foreground/70">
            {MCP_EXAMPLE_QUESTIONS.map((question) => (
              <li key={question}>&ldquo;{question}&rdquo;</li>
            ))}
          </ul>
          <p className="mt-3 leading-relaxed text-foreground/70">
            To try it, add{" "}
            <code className="break-all rounded bg-foreground/5 px-1.5 py-0.5 font-mono text-sm text-foreground">
              {MCP_SERVER_URL}
            </code>{" "}
            as a custom connector in Claude, or in any MCP client. No sign-in is needed.
          </p>
        </div>

        <div>
          <h3 className="text-lg font-semibold">Disclaimers</h3>
          <ul className="mt-3 list-disc space-y-2 pl-5 leading-relaxed text-foreground/70">
            {DISCLAIMERS.map((disclaimer) => (
              <li key={disclaimer}>{disclaimer}</li>
            ))}
          </ul>
        </div>
      </div>
    </section>
  );
}
