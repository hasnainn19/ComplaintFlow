# ComplaintFlow demo site

The website for [ComplaintFlow](../README.md): a live view of the pipeline, a page to try it, the evaluation results and the review queue. Built with Next.js (App Router), TypeScript and Tailwind CSS.

## Running it

Needs Node.js 20.9 or newer (`.nvmrc` pins the version CI uses).

```
cp .env.example .env.local
npm install
npm run dev
```

Then open http://localhost:3000. The site reads from the API at `NEXT_PUBLIC_API_BASE_URL`, so start the backend first (see the [main README](../README.md)).

## API types

`src/lib/api-schema.d.ts` holds TypeScript types generated from the API's OpenAPI schema, so a change in the API shows up as a type error here. After changing the API, from the project root:

```
uv run python -m scripts.export_openapi
cd web
npm run api:types
```

## Scripts

| Script | What it does |
| --- | --- |
| `npm run dev` | Development server with hot reload |
| `npm run build` | Production build |
| `npm run start` | Serves the production build |
| `npm run lint` | ESLint |
| `npm run typecheck` | Generates the route types, then runs the TypeScript compiler |
| `npm run api:types` | Generates the API types from `openapi.json` |
