import { FaGithub } from "react-icons/fa6";

import { PROJECT_LINKS } from "@/lib/links";

import { ExternalLink } from "./external-link";
import { ICON_BUTTON } from "./icon-button";

/** The GitHub logo, linking to the project's repository. */
export function RepoLink() {
  return (
    <ExternalLink
      href={PROJECT_LINKS.repository}
      aria-label="Source code on GitHub"
      title="Source code on GitHub"
      className={ICON_BUTTON}
    >
      <FaGithub className="size-6" />
    </ExternalLink>
  );
}
