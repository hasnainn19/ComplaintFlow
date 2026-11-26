import { ExternalLink } from "@/components/external-link";

const CFPB_DATABASE = "https://www.consumerfinance.gov/data-research/consumer-complaints/";

const LIMITATIONS = [
  "The right answers are the product and issue each consumer picked when filing, so some are wrong or ambiguous, and accuracy is measured against those choices.",
  "Summaries and urgency come from the LLM and are not measured; doing so would need complaints labelled by hand.",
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
          ComplaintFlow is a personal project by Hasnain Naqvi. It shows a complete backend system with machine learning
          at its core: event streaming, workers that recover from failure, a model trained and evaluated on real data,
          and a person in the loop for the cases the model is unsure about.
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

      <div>
        <h3 className="text-lg font-semibold">Limitations</h3>
        <ul className="mt-3 list-disc space-y-2 pl-5 leading-relaxed text-foreground/70">
          {LIMITATIONS.map((limitation) => (
            <li key={limitation}>{limitation}</li>
          ))}
        </ul>
      </div>
    </section>
  );
}
