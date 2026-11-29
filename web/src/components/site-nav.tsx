import Link from "next/link";
import { FaGithub } from "react-icons/fa6";

import { PROJECT_LINKS } from "@/lib/links";

import { ExternalLink } from "./external-link";

// Sections of the home page, then pages of their own
const LINKS = [
  { href: "/#live", label: "Live" },
  { href: "/#try", label: "Try it" },
  { href: "/#how-it-works", label: "How it works" },
  { href: "/#results", label: "Results" },
  { href: "/#about", label: "About" },
  { href: "/review", label: "Review" },
] as const;

export function SiteNav() {
  return (
    <nav aria-label="Main">
      <ul className="flex flex-wrap items-center text-base sm:gap-1">
        {LINKS.map(({ href, label }) => (
          <li key={href}>
            <Link
              href={href}
              className="block whitespace-nowrap rounded-md px-2 py-2 text-foreground/70 transition-colors hover:bg-foreground/5 hover:text-foreground sm:px-3"
            >
              {label}
            </Link>
          </li>
        ))}
        <li>
          <ExternalLink
            href={PROJECT_LINKS.repository}
            aria-label="Source code on GitHub"
            title="Source code on GitHub"
            className="grid size-10 place-items-center rounded-md text-foreground/70 transition-colors hover:bg-foreground/5 hover:text-foreground"
          >
            <FaGithub className="size-6" />
          </ExternalLink>
        </li>
      </ul>
    </nav>
  );
}
