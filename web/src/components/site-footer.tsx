import { PROJECT_LINKS } from "@/lib/links";

import { ExternalLink } from "./external-link";

const FOOTER_LINKS = [
  { href: PROJECT_LINKS.repository, label: "Source code" },
  { href: PROJECT_LINKS.portfolio, label: "Portfolio" },
  { href: PROJECT_LINKS.github, label: "GitHub" },
  { href: PROJECT_LINKS.linkedin, label: "LinkedIn" },
];

export function SiteFooter() {
  return (
    <footer className="border-t border-foreground/10">
      <div className="mx-auto flex w-full max-w-6xl flex-wrap items-center justify-between gap-4 px-6 py-6 text-sm text-foreground/60">
        <p>ComplaintFlow, built by Hasnain Naqvi</p>
        <ul className="flex gap-4">
          {FOOTER_LINKS.map(({ href, label }) => (
            <li key={label}>
              <ExternalLink href={href} className="hover:text-foreground">
                {label}
              </ExternalLink>
            </li>
          ))}
        </ul>
      </div>
    </footer>
  );
}
