# context/

React context shared across the app.

- `auth-context.ts` - the `AuthContext` object and its value type.
- `AuthContext.tsx` - `<AuthProvider>`: current user, auth status, login/logout,
  session restore on page load. Read it with `useAuth()` from `hooks/useAuth.ts`.

Planned:
- `RealtimeContext.tsx` (Stage 5) - single WebSocket connection and channel subscriptions.
