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
