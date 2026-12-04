/** Each count as a share of its row, the complaints with that true product; an empty row stays at 0. */
export function rowShares(matrix: number[][]): number[][] {
  return matrix.map((row) => {
    const total = row.reduce((sum, count) => sum + count, 0);

    return row.map((count) => (total ? count / total : 0));
  });
}

// Shorter product names, so the matrix's column headings fit; any other product keeps its full name
const SHORT_PRODUCTS: Record<string, string> = {
  "Checking or savings account": "Checking or savings",
  "Credit reporting or other personal consumer reports": "Credit reporting",
  "Money transfer, virtual currency, or money service": "Money transfer",
  "Payday loan, title loan, personal loan, or advance loan": "Payday or personal loan",
};

export function shortProduct(product: string): string {
  return SHORT_PRODUCTS[product] ?? product;
}

export type ConfusedPair = { first: string; second: string; count: number };

/** The two products mistaken for each other most often, counting both directions. */
export function mostConfusedPair(labels: string[], matrix: number[][]): ConfusedPair | null {
  let best: ConfusedPair | null = null;

  for (let i = 0; i < labels.length; i++) {
    for (let j = i + 1; j < labels.length; j++) {
      const count = matrix[i][j] + matrix[j][i];
      if (count > 0 && (best === null || count > best.count)) {
        best = { first: labels[i], second: labels[j], count };
      }
    }
  }

  return best;
}

export type ProductScore = { product: string; correct: number; total: number };

/** The product with the smallest share of its complaints classified correctly. */
export function weakestProduct(labels: string[], matrix: number[][]): ProductScore | null {
  let weakest: ProductScore | null = null;

  for (let i = 0; i < labels.length; i++) {
    const total = matrix[i].reduce((sum, count) => sum + count, 0);
    if (!total) {
      continue;
    }

    const correct = matrix[i][i];
    if (weakest === null || correct / total < weakest.correct / weakest.total) {
      weakest = { product: labels[i], correct, total };
    }
  }

  return weakest;
}
