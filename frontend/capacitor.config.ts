import type { CapacitorConfig } from "@capacitor/cli";

// Android app wrapping the same React build (dist/).
// The app talks to the RainPool API at VITE_API_URL, set at build time, e.g.
//   VITE_API_URL=http://10.0.2.2:8000 npm run android:sync   (Android emulator -> host)
//   VITE_API_URL=http://192.168.1.20:8000 npm run android:sync (phone on the same Wi-Fi)
// Plain http is allowed only because this is a local demo backend.
const config: CapacitorConfig = {
  appId: "dev.rainpool.demo",
  appName: "RainPool",
  webDir: "dist",
  server: {
    androidScheme: "http",
    cleartext: true,
  },
  android: {
    allowMixedContent: true,
  },
};

export default config;
