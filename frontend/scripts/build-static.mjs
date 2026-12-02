// Static build for Cloudflare (or any static host): `npm run build:static` -> ./out
// Cross-platform way to set NEXT_OUTPUT=export (npm scripts run in cmd.exe on Windows).
import { spawnSync } from "node:child_process";

if (!process.env.NEXT_PUBLIC_API_URL) {
  console.warn("build-static: NEXT_PUBLIC_API_URL is not set; the dashboard will call http://localhost:8000/api/v1");
}
const result = spawnSync("npx", ["next", "build"], {
  stdio: "inherit",
  shell: true,
  env: { ...process.env, NEXT_OUTPUT: "export", NEXT_TELEMETRY_DISABLED: "1" },
});
process.exit(result.status ?? 1);
