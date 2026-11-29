import { About } from "./_home/about";
import { EvaluationsSection } from "./_home/evaluations-section";
import { HowItWorks } from "./_home/how-it-works";
import { Intro } from "./_home/intro";
import { LiveSection } from "./_home/live-section";
import { TrySection } from "./_home/try-section";

export default function HomePage() {
  return (
    <div className="space-y-24">
      <Intro />
      <LiveSection />
      <TrySection />
      <HowItWorks />
      <EvaluationsSection />
      <About />
    </div>
  );
}
