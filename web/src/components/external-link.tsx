import type { ComponentProps } from "react";

/** A link to another site, opened in a new tab. */
export function ExternalLink(props: ComponentProps<"a">) {
  return <a target="_blank" rel="noopener noreferrer" {...props} />;
}
