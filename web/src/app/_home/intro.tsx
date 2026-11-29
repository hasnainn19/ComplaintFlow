import Link from "next/link";
import type { ReactNode } from "react";

import { ExternalLink } from "@/components/external-link";
import { PROJECT_LINKS } from "@/lib/links";

export function Intro() {
  return (
    <section aria-labelledby="intro-heading" className="max-w-3xl">
      <h1 id="intro-heading" className="text-4xl font-semibold tracking-tight">
        ComplaintFlow
      </h1>
      <p className="mt-4 text-xl text-foreground/80">
        An AI pipeline that triages real consumer complaints about US banks and lenders.
      </p>
      <p className="mt-3 text-foreground/70">
        A fine-tuned model classifies each complaint by product and issue, an LLM summarises it and rates its
        urgency, and complaints the model is unsure about go to a person for review. Everything below is running
        live.
      </p>

      <p className="mt-4 text-sm text-foreground/70">
        Built by Hasnain Naqvi · <ProfileLink href={PROJECT_LINKS.portfolio}>Portfolio</ProfileLink> ·{" "}
        <ProfileLink href={PROJECT_LINKS.github}>GitHub</ProfileLink> ·{" "}
        <ProfileLink href={PROJECT_LINKS.linkedin}>LinkedIn</ProfileLink>
      </p>

      <div className="mt-6 flex flex-wrap gap-3 text-sm font-medium">
        <Link href="#try" className="rounded-md bg-foreground px-4 py-2 text-background">
          Send a complaint
        </Link>
        <ExternalLink
          href={PROJECT_LINKS.repository}
          className="rounded-md border border-foreground/20 px-4 py-2 hover:bg-foreground/5"
        >
          View the code
        </ExternalLink>
      </div>
    </section>
  );
}

function ProfileLink({ href, children }: { href: string; children: ReactNode }) {
  return (
    <ExternalLink href={href} className="underline underline-offset-2 hover:text-foreground">
      {children}
    </ExternalLink>
  );
}
