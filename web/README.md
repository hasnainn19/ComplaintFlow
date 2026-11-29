# ComplaintFlow demo site

The website for [ComplaintFlow](../README.md): a home page with the live pipeline, a box to try it, how it works and the model evaluations, and a page for the review queue. Built with Next.js (App Router), TypeScript and Tailwind CSS.

## Running it

Needs Node.js 22 or newer (`.nvmrc` pins the version CI uses).

```
cp .env.example .env.local
npm install
npm run dev
```

Then open http://localhost:3000. The site reads from the API at `NEXT_PUBLIC_API_BASE_URL`, so start the backend first (see the [main README](../README.md)).

## API types

`src/lib/api-schema.d.ts` holds TypeScript types generated from the API's OpenAPI schema, so a change in the API shows up as a type error here. After changing the API, run this from `web/` (it needs uv and the backend's Python environment):

```
npm run api:update
```

It writes the API's schema to `openapi.json`, then generates the types from it. `npm run api:types` does only the second step, which is what CI runs.

## Scripts

| Script | What it does |
| --- | --- |
| `npm run dev` | Development server with hot reload |
| `npm run build` | Production build |
| `npm run start` | Serves the production build |
| `npm run lint` | ESLint |
| `npm run typecheck` | Generates the route types, then runs the TypeScript compiler |
| `npm test` | Runs the unit tests once with Vitest (`npm run test:watch` reruns them on every change) |
| `npm run api:types` | Generates the API types from `openapi.json` |
| `npm run api:update` | Writes `openapi.json` from the backend, then generates the types |
