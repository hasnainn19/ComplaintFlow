type Props = {
  page: number;
  pages: number;
  onChange: (page: number) => void;
};

/** Previous and Next buttons around the current page number. */
export function Pager({ page, pages, onChange }: Props) {
  const button =
    "rounded-md border border-foreground/15 px-3 py-1.5 transition-colors hover:bg-foreground/5 disabled:pointer-events-none disabled:opacity-40";

  return (
    <nav aria-label="Earlier complaints pages" className="flex items-center justify-between gap-4 text-sm">
      <button type="button" onClick={() => onChange(page - 1)} disabled={page <= 1} className={button}>
        Previous
      </button>
      <span className="text-foreground/60 tabular-nums">
        Page {page} of {pages}
      </span>
      <button type="button" onClick={() => onChange(page + 1)} disabled={page >= pages} className={button}>
        Next
      </button>
    </nav>
  );
}
