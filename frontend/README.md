# HealthGrid frontend

React 19 + TypeScript + Vite + Tailwind CSS v4 + React Router + Axios.
See the root `README.md` for full setup.

```powershell
npm install
npm run dev        # http://localhost:5173 (proxies /api to http://127.0.0.1:8000)
npm test           # Vitest + Testing Library
npm run lint       # oxlint
npm run typecheck  # tsc -b
npm run build      # production bundle in dist/
```

Environment: copy `.env.example` to `.env.local` only if you need to override the defaults.
