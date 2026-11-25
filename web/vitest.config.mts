import { defineConfig } from "vitest/config";

export default defineConfig({
  // Resolves the @/ imports from tsconfig.json, as Next.js does
  resolve: { tsconfigPaths: true },
  test: {
    include: ["src/**/*.test.ts"],
    // The API client needs an address to load; no test calls it
    env: { NEXT_PUBLIC_API_BASE_URL: "http://localhost:8000" },
  },
});
