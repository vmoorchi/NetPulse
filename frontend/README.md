# NetPulse dashboard

Start the FastAPI backend on `127.0.0.1:8000` from the `fastapiCapstone-` directory as described in its README. Then run:

```powershell
cd frontend
npm install
npm run dev
```

Open the URL printed by Vite. Its development server proxies `/api/devices` and `/api/analytics/devices` to the FastAPI backend. Use **Add Device** to register a router, switch, or server with a device ID, name, IPv4 address, and initial status. Successful registration refreshes the inventory, summary cards, and analytics. Search, status, and device-type controls send their selected values as query parameters to `GET /devices`; the summary cards continue to reflect the full inventory. Device analytics show counts by type and status, repeated-alert devices, total alerts, and the latest alerts from `GET /analytics/devices`. `npm run build` type-checks and builds the frontend; the Vite development proxy is not a production proxy.

The proxy defaults to `http://127.0.0.1:8000`. To use a backend on a different local port, set `NETPULSE_API_TARGET` before starting Vite, for example `$env:NETPULSE_API_TARGET = 'http://127.0.0.1:8001'`.
