import { TryIt } from "./try-it";

export function TrySection() {
  return (
    <section id="try" aria-labelledby="try-heading" className="scroll-mt-20">
      <h2 id="try-heading" className="text-2xl font-semibold tracking-tight">
        Try it
      </h2>
      <p className="mt-2 max-w-3xl text-foreground/70">
        Send a complaint of your own, or a real one from the CFPB database, and follow it through the pipeline.
        Each visitor can send 10 an hour.
      </p>

      <div className="mt-8">
        <TryIt />
      </div>
    </section>
  );
}
