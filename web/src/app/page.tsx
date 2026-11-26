import { LiveSection } from "./_home/live-section";
import { ResultsSection } from "./_home/results-section";
import { TrySection } from "./_home/try-section";

export default function HomePage() {
  return (
    <div className="space-y-24">
      <LiveSection />
      <TrySection />
      <ResultsSection />
    </div>
  );
}
