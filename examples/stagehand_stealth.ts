/**
 * Use DDShift as a drop-in antidetect multi-profile backend for Stagehand / Playwright (TypeScript).
 *
 * Usage:
 *   DDSHIFT_TOKEN=<token> DDSHIFT_PROFILE_ID=<id> npx tsx examples/stagehand_stealth.ts
 */
import { Stagehand } from "@browserbasehq/stagehand";

const API_BASE = process.env.DDSHIFT_API_URL ?? "http://127.0.0.1:8765/api/v1";
const TOKEN = process.env.DDSHIFT_TOKEN ?? "";
const PROFILE_ID = process.env.DDSHIFT_PROFILE_ID ?? "";

async function getDDShiftCdpUrl(profileId: string): Promise<string> {
  const headers: Record<string, string> = TOKEN
    ? { Authorization: `Bearer ${TOKEN}` }
    : {};
  await fetch(`${API_BASE}/profiles/${profileId}/launch`, {
    method: "POST",
    headers,
  });
  const res = await fetch(`${API_BASE}/profiles/${profileId}/cdp`, { headers });
  const json = (await res.json()) as { data?: { cdp_url?: string } };
  if (!json.data?.cdp_url) {
    throw new Error(`Failed to resolve DDShift CDP URL for profile ${profileId}`);
  }
  return json.data.cdp_url;
}

async function main() {
  if (!PROFILE_ID) {
    throw new Error("Set DDSHIFT_PROFILE_ID to an existing DDShift profile ID.");
  }
  const cdpUrl = await getDDShiftCdpUrl(PROFILE_ID);

  const stagehand = new Stagehand({
    env: "LOCAL",
    localBrowserLaunchOptions: { cdpUrl },
  });
  await stagehand.init();
  await stagehand.page.goto("https://www.browserscan.net/");
  console.log("Connected to DDShift stealth kernel:", await stagehand.page.title());
  await stagehand.close();
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
