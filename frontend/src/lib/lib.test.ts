import { describe, expect, it } from "vitest";
import { alertKey } from "../pages/Alerts";
import type { Forecast, ForecastDay } from "./api";
import { inr, pct, shortHash } from "./format";
import { strings, translate } from "./i18n";

const day = (overall: number, level: ForecastDay["level"], flood = overall, drought = 0): ForecastDay => ({
  day: 1, date: "2026-11-24", rain_mm: 0, temp_max_c: 30, flood, drought, overall, level,
});
const fc = (peak: ForecastDay | null): Forecast => ({ days: [], peak, weather: { source: "x", simulated: true } });

describe("i18n", () => {
  it("substitutes variables and falls back to English", () => {
    expect(translate("en", "coverageLine", { amount: "₹50,000" })).toContain("₹50,000");
    expect(translate("ta", "appName")).toBe("RainPool"); // no Tamil key -> English
  });

  it("has Tamil for every farmer-facing navigation and alert string", () => {
    for (const k of ["navHome", "navAlerts", "navCover", "navPayouts", "legal", "alertFloodHigh",
      "alertDroughtHigh", "alertSome", "alertNone", "riskToday", "level_green", "level_amber", "level_red"] as const) {
      expect(strings.ta[k], k).toBeTruthy();
    }
  });

  it("keeps the spec's legal footer wording", () => {
    expect(strings.en.legal).toBe("Demo only. Real deployment requires licensed insurer partners.");
  });

  it("Tamil placeholders match English placeholders", () => {
    for (const [k, v] of Object.entries(strings.ta)) {
      const want = (strings.en[k as keyof typeof strings.en].match(/\{\w+\}/g) ?? []).sort();
      expect((v!.match(/\{\w+\}/g) ?? []).sort(), k).toEqual(want);
    }
  });
});

describe("alerts", () => {
  it("picks the message from the forecast peak", () => {
    expect(alertKey(fc(null)).key).toBe("alertNone");
    expect(alertKey(fc(day(30, "green"))).key).toBe("alertNone");
    expect(alertKey(fc(day(50, "amber"))).key).toBe("alertSome");
    expect(alertKey(fc(day(82, "red", 82, 10))).key).toBe("alertFloodHigh");
    expect(alertKey(fc(day(75, "red", 5, 75))).key).toBe("alertDroughtHigh");
  });
});

describe("format", () => {
  it("formats rupees, percent and hashes", () => {
    expect(inr(25000)).toBe("₹25,000");
    expect(pct(82.4)).toBe("82%");
    expect(shortHash("003bc59c916c712d96998872bd57d77a3b82ccb07c95ced89ee0bb91bfd0faa6", 4)).toBe("0x003b…faa6");
  });
});
