import type { Confusion } from "@/lib/api";
import { mostConfusedPair, rowShares, shortProduct, weakestProduct } from "@/lib/confusion";

// Cells holding at least this share of their row are dark enough to need white text
const WHITE_TEXT_FROM = 0.55;

export function ConfusionMatrix({ labels, matrix }: Confusion) {
  const shares = rowShares(matrix);
  const totals = matrix.map((row) => row.reduce((sum, count) => sum + count, 0));

  return (
    <div className="overflow-x-auto rounded-lg border border-foreground/10">
      <table className="w-full min-w-[52rem] table-fixed text-sm tabular-nums">
        <caption className="sr-only">
          Rows are the true product and columns the product the classifier chose; each cell counts complaints.
        </caption>

        <thead className="text-foreground/60">
          <tr>
            <th scope="col" className="w-44 px-3 py-2 text-left align-bottom text-xs font-medium">
              True product ↓ / chosen →
            </th>
            {labels.map((label) => (
              <th key={label} scope="col" className="px-1 py-2 align-bottom text-xs font-medium leading-tight">
                {shortProduct(label)}
              </th>
            ))}
          </tr>
        </thead>

        <tbody>
          {matrix.map((row, i) => (
            <tr key={labels[i]}>
              <th scope="row" className="px-3 py-1 text-left text-xs font-medium leading-tight">
                {shortProduct(labels[i])}
              </th>
              {row.map((count, j) => (
                <MatrixCell
                  key={labels[j]}
                  count={count}
                  share={shares[i][j]}
                  title={`${count} of ${totals[i]} ${labels[i]} complaints classified as ${labels[j]}`}
                />
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

type CellProps = {
  count: number;
  share: number;
  title: string;
};

function MatrixCell({ count, share, title }: CellProps) {
  // Empty cells stay blank, so the mistakes that did happen stand out
  if (!count) {
    return <td className="p-0.5" />;
  }

  return (
    <td className="p-0.5">
      <div
        title={title}
        className={`rounded py-2 text-center ${share >= WHITE_TEXT_FROM ? "text-white" : ""}`}
        style={{ background: `color-mix(in oklab, var(--chart-1) ${Math.round(share * 100)}%, transparent)` }}
      >
        {count}
      </div>
    </td>
  );
}

/** What the matrix shows, in a few sentences worked out from its counts. */
export function ConfusionNotes({ labels, matrix }: Confusion) {
  const pair = mostConfusedPair(labels, matrix);
  const weakest = weakestProduct(labels, matrix);

  return (
    <p className="mt-4 max-w-3xl text-sm text-foreground/70">
      A perfect classifier would put every complaint on the diagonal.
      {pair && (
        <>
          {" "}
          Most of its mistakes are between products that overlap in real life:{" "}
          <span className="text-foreground">{shortProduct(pair.first)}</span> and{" "}
          <span className="text-foreground">{shortProduct(pair.second)}</span> are confused most often ({pair.count}{" "}
          complaints between them), since one complaint can fit both.
        </>
      )}
      {weakest && (
        <>
          {" "}
          Products with few complaints tend to do worst:{" "}
          <span className="text-foreground">{shortProduct(weakest.product)}</span> has {weakest.correct} of{" "}
          {weakest.total} right.
        </>
      )}
    </p>
  );
}
