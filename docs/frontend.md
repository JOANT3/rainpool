# RainPool frontend

> Demo only. Real deployment requires licensed insurer partners.

## Design direction (from the `ui-ux-pro-max` skill)

- **Style:** "Organic Biophilic": earth green + harvest gold, rounded cards,
  calm and trustworthy. Subtle motion only (motion 2/10), respects
  `prefers-reduced-motion`.
- **Colour tokens** (`src/index.css`), light and dark, every text pair at least
  4.5:1: primary `#15803D`, accent `#A16207`, ink `#0F1F14` on `#F4F8F1`.
  Risk colours: green `#15803D`, amber `#B45309`, red `#B91C1C`.
- **Never colour alone:** every risk level is an icon + words + colour
  ("Low risk", "Some risk", "High risk"); evidence bars show the number and
  "no data" for missing sources.
- **Type:** Noto Sans + Noto Sans Tamil, bundled with Fontsource (works offline
  in the Android app). 17 px body, 1.6 line height (1.75 for Tamil).
- **Layout:** single column, `max-w-md`, bottom navigation with 5 labelled
  icons, 48 px+ touch targets, safe-area padding, sticky header with the
  language toggle, legal footer on every screen.
- **Icons:** Phosphor (`@phosphor-icons/react`), no emoji.
- **Charts:** Recharts. Forecast = risk line with green/amber/red bands, value
  labels on each point, rain bars, legend, and a screen-reader table. Gauge =
  semicircle with the three zones.

21st.dev components were not used: its MCP server was not connected in this
session. The same building blocks (bottom nav, gauge, step timeline, status
pills, segmented language toggle) were built by hand in the same
shadcn/Tailwind style and can be swapped for 21st.dev parts later.

## Pages

| Route | Page |
|---|---|
| `#/` | Dashboard: crop, risk gauge, flood/drought/stress, sensor values + 24 h chart, cover, shortcuts, events |
| `#/alerts` | Alert message from the 7-day forecast peak + forecast chart |
| `#/policy` | Cover in plain words: when a flood or drought pays, tiers and amounts |
| `#/payouts` | Payments with the 4-step timeline and a payment record |
| `#/events/:id` | Evidence bars, verification checklist, payout rules, pay button, record check |
| `#/demo` | Scenario buttons, speed slider, reset |

Farmer views avoid blockchain and AI words: "Payment sent", "Payment record",
"How sure we are". The event detail page shows the technical checks for judges.

## Language

`src/lib/i18n.tsx`: English is the source; Tamil covers navigation, dashboard,
alerts, cover and payouts. Missing Tamil strings fall back to English. The
Tamil is a first draft and needs review by a native speaker before real use.

## Android

Capacitor 7 wraps the same build (`dist/`) as `dev.rainpool.demo`. The API URL
is baked in at build time with `VITE_API_URL`. Plain http is enabled only for
the local demo backend.
