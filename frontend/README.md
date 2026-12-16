# Proofline frontend

React + TypeScript (Vite). See the [main README](../README.md) for setup.

```bash
npm install
npm run dev     # http://localhost:5173, proxies /api to the backend on :8000
npm run build   # outputs dist/, which the backend serves
```

`src/steps.tsx` holds the three human checkpoints; `src/components.tsx` holds the proof line, the time meter and voice input.
