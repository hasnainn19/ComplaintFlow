"use client";

import { use } from "react";

import type { Sample } from "@/lib/api";

type Props = {
  examples: Promise<Sample[]>;
  onPick: (example: Sample) => void;
};

/** A list of real complaints to start from, each named by the product and issue its consumer chose. */
export function ExamplePicker({ examples: loading, onPick }: Props) {
  const examples = use(loading);
  if (examples.length === 0) {
    return null;
  }

  return (
    <div>
      <label htmlFor="example" className="text-sm font-medium">
        Start from a real complaint <span className="font-normal text-foreground/60">(optional)</span>
      </label>
      <select
        id="example"
        defaultValue=""
        onChange={(event) => {
          const example = examples[Number(event.target.value)];
          if (example) {
            onPick(example);
          }
        }}
        className="mt-1 w-full rounded-lg border border-foreground/20 bg-background p-2 text-sm"
      >
        <option value="" disabled>
          Choose one to fill in the form…
        </option>
        {examples.map((example, index) => (
          <option key={index} value={index}>
            {example.product} · {example.issue}
          </option>
        ))}
      </select>
    </div>
  );
}
