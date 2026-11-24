# ComplaintFlow demo site

The website for [ComplaintFlow](../README.md): a live view of the pipeline, a page to try it, the evaluation results and the review queue. Built with Next.js (App Router), TypeScript and Tailwind CSS.

## Running it

Needs Node.js 20.9 or newer (`.nvmrc` pins the version CI uses).

```
npm install
npm run dev
```

Then open http://localhost:3000.

## Scripts

| Script | What it does |
| --- | --- |
| `npm run dev` | Development server with hot reload |
| `npm run build` | Production build |
| `npm run start` | Serves the production build |
| `npm run lint` | ESLint |
| `npm run typecheck` | Generates the route types, then runs the TypeScript compiler |
