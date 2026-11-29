# web

Nuxt UI for Allgreen. The home screen is service health. It polls `GET /checklistapp/get_items` on serviceapi, and the service card reads adminapi.

Author: [Anton Itskovich](https://github.com/itskovichanton/)

## Run

```bash
npm install
npm run dev
```

http://localhost:3000

The API addresses come from Nuxt runtime config:

| Variable | Default |
| --- | --- |
| `NUXT_PUBLIC_SERVICE_API_URL` | `http://localhost:8081` |
| `NUXT_PUBLIC_ADMIN_API_URL` | `http://localhost:8082` |
| `NUXT_PUBLIC_SENTRY_URL` | empty |

A comma-separated list is allowed. The browser must be able to reach those URLs. Inside Docker Compose they stay `http://localhost:8081` and `http://localhost:8082`, because the ports are published on the host.

## Production build

```bash
npm run build
node .output/server/index.mjs
```

The Docker image does that. See the root `README.md`.
