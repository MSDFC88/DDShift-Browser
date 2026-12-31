# ddshift

Open-source **anti-detect Chromium browser** (`159.0.8154.113`, 10 orthogonal C++ patches) with per-profile isolation, loopback proxy authentication bridge, and zero-dependency Node.js / TypeScript CDP integration for **Playwright**, **Puppeteer**, **Stagehand**, and AI Agents.

- **Zero runtime dependencies** — pure Node.js 18+ ESM & CommonJS + TypeScript types
- **Real C++ Chromium patches** — WebGL, WebGPU, Canvas/ClientRects/Audio noise, hardware anti-correlation, WebRTC relay, port-scan protection, compliant external Widevine CDM, native zero-DOM toolbar & Dock/Taskbar profile badges (`39` native capabilities)
- **Automatic SHA-256 verified kernel downloads** — shares the exact same local kernel cache with `pip install ddshift` and DDShift Desktop

## Quick Start

```bash
npm install ddshift
npx ddshift install    # Optional: pre-fetch & SHA-256 verify patched Chromium 159
```

### Playwright / Stagehand / Puppeteer

```ts
import { chromium } from "playwright";
import { launchBrowser } from "ddshift";

const ddshift = await launchBrowser({
  profile: "us-demo-1",                          // Persistent cookies + stable fingerprint
  proxy: "socks5://user:pass@proxy.example:1080", // Auth handled via private loopback bridge
  osFamily: "auto",                              // "auto" | "macos" | "windows" | "linux" | "android" | "ios"
});

try {
  const browser = await ddshift.connectPlaywright({ chromium });
  const page = browser.contexts()[0].pages()[0];
  await page.goto("https://bot.sannysoft.com");
} finally {
  await ddshift.close();
}
```

### CLI

```bash
npx ddshift version
npx ddshift kernels
npx ddshift install
npx ddshift launch --profile us-demo-1 --url https://example.com
```

## Proxy bridge limits

The authenticated proxy bridge listens on IPv4 loopback. Each bridge accepts
up to 128 simultaneous client sockets, with a shared budget of 512 across
bridges in the same SDK instance. Idle clients occupy slots. Browser exit or
`await browser.close()` closes the bridge and its pending connections.

The Node SDK checks the proxy request format and the loopback address.
Other local processes can still send valid proxy requests. Use a separate
machine or operating system environment when local programs are untrusted.
The desktop Python service also checks which process owns the client socket.

## Links

- GitHub Repository: https://github.com/yushui2022/Moltskin-Browser
- PyPI Package (`pip install ddshift`): https://pypi.org/project/moltskin/
- Desktop Releases (macOS / Windows): https://github.com/yushui2022/Moltskin-Browser/releases
