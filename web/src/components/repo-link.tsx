import { FaGithub } from "react-icons/fa6";

import { PROJECT_LINKS } from "@/lib/links";

import { ExternalLink } from "./external-link";

/** The GitHub logo, linking to the project's repository. */
export function RepoLink() {
  return (
    <ExternalLink
      href={PROJECT_LINKS.repository}
      aria-label="Source code on GitHub"
      title="Source code on GitHub"
      className="grid size-10 place-items-center rounded-md text-foreground/70 transition-colors hover:bg-foreground/5 hover:text-foreground"
    >
      <FaGithub className="size-6" />
    </ExternalLink>
  );
}
