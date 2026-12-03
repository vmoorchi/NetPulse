# NetPulse dashboard

Start the FastAPI backend on `127.0.0.1:8000` from the `fastapiCapstone-` directory as described in its README. Then run:

```powershell
cd frontend
npm install
npm run dev
```

Open the URL printed by Vite. Its development server proxies `/api/devices` to the backend's `GET /devices` and `POST /devices` endpoints. Use **Add Device** to register a router, switch, or server with a device ID, name, IPv4 address, and initial status. Successful registration refreshes the inventory and summary cards. Search, status, and device-type controls send their selected values as query parameters to `GET /devices`; the summary cards continue to reflect the full inventory. `npm run build` type-checks and builds the frontend; the Vite development proxy is not a production proxy.
