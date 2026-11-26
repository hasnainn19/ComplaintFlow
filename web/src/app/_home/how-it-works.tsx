import type { ReactNode } from "react";

const STEPS: { title: string; body: ReactNode }[] = [
  {
    title: "Intake",
    body: (
      <>
        Complaints come from the Try it box or from the demo feed, which sends a real CFPB complaint every 10
        seconds. A FastAPI service saves each one to PostgreSQL, publishes it to the Kafka topic{" "}
        <Code>complaints.raw</Code> and replies straight away.
      </>
    ),
  },
  {
    title: "Classification",
    body: (
      <>
        A ModernBERT model, fine-tuned on 97,407 past complaints, picks one of the 85 product and issue pairs that
        consumers chose when filing. It runs as an ONNX model on the CPU and answers in a fraction of a second.
      </>
    ),
  },
  {
    title: "Review",
    body: (
      <>
        When the model is less than 30% confident, the complaint goes to a person, who confirms or corrects it on the
        Review page. That threshold comes from the chart in Results: it sends about 7% of complaints to review and
        makes the answers kept more accurate.
      </>
    ),
  },
  {
    title: "Summary and urgency",
    body: (
      <>
        Separately, an LLM (GPT-6 Luna) writes a short summary and rates the urgency. It is capped at 500 calls a day,
        and text it has seen before reuses its earlier summary, so classification never waits for it.
      </>
    ),
  },
  {
    title: "Reliability",
    body: (
      <>
        A message that fails is retried after 5 seconds, 30 seconds and 2 minutes, then set aside on a dead-letter
        topic. A worker stopped mid-run picks up where it left off without losing or repeating a complaint, which an
        integration test checks.
      </>
    ),
  },
  {
    title: "Live updates",
    body: (
      <>
        Each step announces itself on Kafka, and the API streams those events to this page with Server-Sent Events.
        That is how the feed above fills in.
      </>
    ),
  },
];

const STACK = [
  "Python",
  "FastAPI",
  "Kafka",
  "PostgreSQL",
  "ONNX Runtime",
  "OpenAI",
  "Docker",
  "Next.js",
  "TypeScript",
  "Tailwind CSS",
];

export function HowItWorks() {
  return (
    <section id="how-it-works" aria-labelledby="how-it-works-heading">
      <h2 id="how-it-works-heading" className="text-2xl font-semibold tracking-tight">
        How it works
      </h2>
      <p className="mt-2 max-w-3xl text-foreground/70">
        Each complaint passes through Kafka from one worker to the next, so every step can fail, retry or be scaled
        on its own.
      </p>

      <ol className="mt-8 grid gap-x-10 gap-y-8 sm:grid-cols-2">
        {STEPS.map(({ title, body }, index) => (
          <li key={title} className="flex gap-4">
            <span
              aria-hidden
              className="flex size-7 shrink-0 items-center justify-center rounded-full bg-foreground/[0.06] text-sm font-medium tabular-nums"
            >
              {index + 1}
            </span>
            <div>
              <h3 className="font-medium">{title}</h3>
              <p className="mt-1 text-sm leading-relaxed text-foreground/70">{body}</p>
            </div>
          </li>
        ))}
      </ol>

      <h3 className="mt-10 text-sm font-medium">Built with</h3>
      <ul className="mt-3 flex flex-wrap gap-2 text-sm">
        {STACK.map((name) => (
          <li key={name} className="rounded-full border border-foreground/15 px-3 py-1 text-foreground/80">
            {name}
          </li>
        ))}
      </ul>
    </section>
  );
}

function Code({ children }: { children: ReactNode }) {
  return <code className="rounded bg-foreground/[0.06] px-1 py-0.5 font-mono text-xs">{children}</code>;
}
