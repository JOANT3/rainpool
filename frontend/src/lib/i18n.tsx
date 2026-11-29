/**
 * English / Tamil strings (spec section 13). Plain words, no blockchain or AI
 * jargon in farmer views. Missing Tamil keys fall back to English.
 * Tamil text is a first draft and should be reviewed by a native speaker.
 */
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";

const en = {
  appName: "RainPool",
  tagline: "Predict the risk. Protect the crop. Pay automatically. Recover faster.",
  legal: "Demo only. Real deployment requires licensed insurer partners.",
  navHome: "Home",
  navAlerts: "Alerts",
  navCover: "Cover",
  navPayouts: "Payouts",
  navDemo: "Demo",
  langLabel: "Language",

  // dashboard
  myFarm: "My farm",
  acres: "acres",
  crop_rice: "Rice",
  crop_groundnut: "Groundnut",
  crop_cotton: "Cotton",
  stage_flowering: "flowering stage",
  stage_seedling: "seedling stage",
  stage_tillering: "tillering stage",
  stage_grain_fill: "grain filling stage",
  riskToday: "Crop risk today",
  level_green: "Low risk",
  level_amber: "Some risk",
  level_red: "High risk",
  levelHint_green: "Your field looks fine right now.",
  levelHint_amber: "Keep an eye on your field.",
  levelHint_red: "Take action to protect your crop.",
  flood: "Flood",
  drought: "Drought",
  cropStress: "Crop stress",
  sensorNow: "Field sensor, now",
  rain24h: "Rain, last 24 h",
  soil: "Soil moisture",
  water: "Water in field",
  temp: "Temperature",
  humidity: "Humidity",
  battery: "Sensor battery",
  sensorOnline: "Sensor working",
  sensorOffline: "Sensor not sending",
  last24h: "Last 24 hours",
  coverage: "Your cover",
  coverageLine: "Up to {amount} if a flood or drought hits your farm.",
  seeAlerts: "Alerts",
  seeCover: "Insurance",
  seePayouts: "Payouts",
  noReadings: "No sensor readings yet. Start the sensor (or the simulator) and this page fills in.",
  cantReach: "Can't reach RainPool. Check the connection and try again.",
  retry: "Try again",
  loading: "Loading…",
  updated: "Updated {time}",
  events: "Events on your farm",
  noEvents: "No flood or drought events so far.",

  // alerts
  next7: "Risk for the next 7 days",
  today: "Today",
  alertFloodHigh: "High flood risk predicted for your farm. Prepare your field and monitor the situation.",
  alertDroughtHigh: "High drought risk predicted for your farm. Save water and watch soil moisture.",
  alertSome: "Some risk in the coming days. Keep an eye on your field.",
  alertNone: "No big risk in the next 7 days.",
  peakOn: "Highest on {day}: {pct}",
  peakToday: "Highest today: {pct}",
  rainMm: "Rain",
  forecastSource: "Weather source: {source}",
  chartSummary: "Forecast risk by day",

  // policy
  yourCover: "Your insurance cover",
  coverAmount: "Cover amount",
  whenFlood: "When does a flood pay?",
  floodRule: "If it rains more than {rain} mm in a day and the water in your field stays above {level} cm for {hours} hours.",
  whenDrought: "When does a drought pay?",
  droughtRule: "If there is no real rain for {days} days and soil moisture falls below {soil}%.",
  howMuch: "How much is paid?",
  tier_moderate: "Moderate",
  tier_severe: "Severe",
  tier_extreme: "Extreme",
  tierRain: "rain from {mm} mm in 24 h",
  season: "Cover period: {from} to {to}",
  rulesDecide: "Fixed rules decide the payment, not a computer guess. Every reading is checked against nearby sensors and the weather first.",
  placeholderNote: "Thresholds are simulated placeholders, not actuarially validated.",

  // payouts
  yourPayouts: "Your payments",
  noPayouts: "No payments yet. When a covered flood or drought is confirmed, the payment appears here.",
  totalPaid: "Total paid",
  step_verified: "Event confirmed",
  step_rules: "Insurance rules checked",
  step_sent: "Payment sent",
  step_paid: "Money received",
  receipt: "Payment record",
  simulatedPay: "Simulated payment (no real money)",
  demoCurrency: "demo currency",

  // event detail
  eventDetail: "Event details",
  status_verified: "Confirmed",
  status_anomaly: "Sensor problem",
  status_insufficient_data: "Not enough data yet",
  howSure: "How sure we are",
  evidenceTitle: "What each source says",
  src_iot: "Rain sensor",
  src_water_level: "Water level",
  src_soil: "Soil",
  src_weather: "Weather",
  src_satellite: "Satellite (simulated)",
  noData: "no data",
  checksTitle: "Checks",
  payoutRules: "Payment rules",
  payNow: "Check rules and pay",
  paying: "Checking…",
  verifyIntegrity: "Check the record",
  integrityOk: "The record matches.",
  integrityBad: "The record does not match.",
  manualReview: "A person must review this event.",
  backToHome: "Back",

  // demo
  demoTitle: "Demo controls",
  demoIntro: "Switch what the simulated sensors report. No hardware needed: run the simulator and it follows these buttons.",
  scenario: "Scenario",
  speed: "Speed",
  speedHint: "{n}x: one simulated minute every {s} s",
  reset: "Reset demo",
  resetDone: "Demo reset.",
  active: "Active",
  payoutsMode_onchain: "Payments go through the local test chain.",
  payoutsMode_simulated: "Payments are simulated (no chain configured).",
};

export type Key = keyof typeof en;

const ta: Partial<Record<Key, string>> = {
  tagline: "ஆபத்தை முன்கூட்டியே அறியுங்கள். பயிரைக் காப்போம். தானாகப் பணம் கிடைக்கும். விரைவில் மீளுங்கள்.",
  legal: "இது செயல்விளக்கம் மட்டுமே. உண்மையான பயன்பாட்டிற்கு உரிமம் பெற்ற காப்பீட்டு நிறுவனங்கள் தேவை.",
  navHome: "முகப்பு",
  navAlerts: "எச்சரிக்கை",
  navCover: "காப்பீடு",
  navPayouts: "பணம்",
  navDemo: "டெமோ",
  langLabel: "மொழி",

  myFarm: "என் வயல்",
  acres: "ஏக்கர்",
  crop_rice: "நெல்",
  crop_groundnut: "நிலக்கடலை",
  crop_cotton: "பருத்தி",
  stage_flowering: "பூக்கும் பருவம்",
  stage_seedling: "நாற்று பருவம்",
  stage_tillering: "தூர் கட்டும் பருவம்",
  stage_grain_fill: "கதிர் முற்றும் பருவம்",
  riskToday: "இன்றைய பயிர் ஆபத்து",
  level_green: "குறைந்த ஆபத்து",
  level_amber: "சிறிது ஆபத்து",
  level_red: "அதிக ஆபத்து",
  levelHint_green: "இப்போது உங்கள் வயல் நன்றாக உள்ளது.",
  levelHint_amber: "உங்கள் வயலைக் கவனித்து வாருங்கள்.",
  levelHint_red: "பயிரைக் காக்க உடனே நடவடிக்கை எடுங்கள்.",
  flood: "வெள்ளம்",
  drought: "வறட்சி",
  cropStress: "பயிர் அழுத்தம்",
  sensorNow: "வயல் சென்சார், இப்போது",
  rain24h: "மழை, கடந்த 24 மணி",
  soil: "மண் ஈரம்",
  water: "வயலில் நீர்",
  temp: "வெப்பநிலை",
  humidity: "ஈரப்பதம்",
  battery: "சென்சார் பேட்டரி",
  sensorOnline: "சென்சார் இயங்குகிறது",
  sensorOffline: "சென்சார் தகவல் அனுப்பவில்லை",
  last24h: "கடந்த 24 மணி நேரம்",
  coverage: "உங்கள் காப்பீடு",
  coverageLine: "வெள்ளம் அல்லது வறட்சி வந்தால் {amount} வரை.",
  seeAlerts: "எச்சரிக்கை",
  seeCover: "காப்பீடு",
  seePayouts: "பணம்",
  noReadings: "இன்னும் சென்சார் தகவல் இல்லை. சென்சாரை (அல்லது சிமுலேட்டரை) இயக்கினால் இங்கே தெரியும்.",
  cantReach: "RainPool-ஐ அணுக முடியவில்லை. இணைப்பைச் சரிபார்த்து மீண்டும் முயலுங்கள்.",
  retry: "மீண்டும் முயல்க",
  loading: "ஏற்றுகிறது…",
  updated: "{time} புதுப்பிக்கப்பட்டது",
  events: "உங்கள் வயலில் நிகழ்வுகள்",
  noEvents: "இதுவரை வெள்ளம் அல்லது வறட்சி நிகழ்வு இல்லை.",

  next7: "அடுத்த 7 நாட்களுக்கான ஆபத்து",
  today: "இன்று",
  alertFloodHigh: "உங்கள் வயலுக்கு அதிக வெள்ள ஆபத்து கணிக்கப்பட்டுள்ளது. வயலைத் தயார் செய்து, நிலைமையைக் கவனியுங்கள்.",
  alertDroughtHigh: "உங்கள் வயலுக்கு அதிக வறட்சி ஆபத்து கணிக்கப்பட்டுள்ளது. நீரைச் சேமித்து, மண் ஈரத்தைக் கவனியுங்கள்.",
  alertSome: "வரும் நாட்களில் சிறிது ஆபத்து உள்ளது. உங்கள் வயலைக் கவனித்து வாருங்கள்.",
  alertNone: "அடுத்த 7 நாட்களில் பெரிய ஆபத்து இல்லை.",
  peakOn: "அதிகபட்சம் {day}: {pct}",
  peakToday: "இன்று அதிகபட்சம்: {pct}",
  rainMm: "மழை",
  forecastSource: "வானிலை தகவல்: {source}",
  chartSummary: "நாள் வாரியான ஆபத்து கணிப்பு",

  yourCover: "உங்கள் காப்பீடு",
  coverAmount: "காப்பீட்டுத் தொகை",
  whenFlood: "வெள்ளத்திற்கு எப்போது பணம்?",
  floodRule: "ஒரு நாளில் {rain} மி.மீ.க்கு மேல் மழை பெய்து, வயலில் நீர் {hours} மணி நேரம் {level} செ.மீ.க்கு மேல் நின்றால்.",
  whenDrought: "வறட்சிக்கு எப்போது பணம்?",
  droughtRule: "{days} நாட்கள் சரியான மழை இல்லாமல், மண் ஈரம் {soil}%க்குக் கீழே குறைந்தால்.",
  howMuch: "எவ்வளவு பணம்?",
  tier_moderate: "மிதமான",
  tier_severe: "கடுமையான",
  tier_extreme: "மிகக் கடுமையான",
  tierRain: "24 மணியில் {mm} மி.மீ. மழையிலிருந்து",
  season: "காப்பீட்டுக் காலம்: {from} முதல் {to} வரை",
  rulesDecide: "பணம் வழங்குவதை நிலையான விதிகளே முடிவு செய்கின்றன, கணினியின் ஊகம் அல்ல. ஒவ்வொரு அளவீடும் அருகிலுள்ள சென்சார்கள் மற்றும் வானிலையுடன் முதலில் சரிபார்க்கப்படுகிறது.",
  placeholderNote: "இந்த வரம்புகள் மாதிரி மதிப்புகள்; காப்பீட்டுக் கணக்கீட்டால் உறுதிசெய்யப்படவில்லை.",

  yourPayouts: "உங்கள் பணம்",
  noPayouts: "இன்னும் பணம் வழங்கப்படவில்லை. காப்பீட்டில் உள்ள வெள்ளம் அல்லது வறட்சி உறுதியானால், பணம் இங்கே தெரியும்.",
  totalPaid: "மொத்தம் வழங்கியது",
  step_verified: "நிகழ்வு உறுதியானது",
  step_rules: "காப்பீட்டு விதிகள் சரிபார்க்கப்பட்டன",
  step_sent: "பணம் அனுப்பப்பட்டது",
  step_paid: "பணம் கிடைத்தது",
  receipt: "பண பதிவு",
  simulatedPay: "மாதிரி பணம் (உண்மையான பணம் இல்லை)",
  demoCurrency: "டெமோ நாணயம்",

  eventDetail: "நிகழ்வு விவரம்",
  status_verified: "உறுதியானது",
  status_anomaly: "சென்சார் பிரச்சனை",
  status_insufficient_data: "போதுமான தகவல் இல்லை",
  howSure: "எவ்வளவு உறுதி",
  evidenceTitle: "ஒவ்வொரு ஆதாரமும் சொல்வது",
  src_iot: "மழை சென்சார்",
  src_water_level: "நீர் மட்டம்",
  src_soil: "மண்",
  src_weather: "வானிலை",
  src_satellite: "செயற்கைக்கோள் (மாதிரி)",
  noData: "தகவல் இல்லை",
  checksTitle: "சரிபார்ப்புகள்",
  payoutRules: "பண விதிகள்",
  manualReview: "இந்த நிகழ்வை ஒருவர் நேரில் பார்க்க வேண்டும்.",
  backToHome: "பின்செல்",
};

const DICTS: Record<Lang, Partial<Record<Key, string>>> = { en, ta };
export type Lang = "en" | "ta";

export function translate(lang: Lang, key: Key, vars?: Record<string, string | number>): string {
  let s = DICTS[lang][key] ?? en[key] ?? key;
  if (vars) for (const [k, v] of Object.entries(vars)) s = s.split(`{${k}}`).join(String(v));
  return s;
}

/** Look up a dynamic key like `level_red`, falling back to the raw value. */
export function translateMaybe(lang: Lang, key: string, fallback: string): string {
  return key in en ? translate(lang, key as Key) : fallback;
}

interface I18n {
  lang: Lang;
  setLang: (l: Lang) => void;
  t: (key: Key, vars?: Record<string, string | number>) => string;
  tx: (key: string, fallback: string) => string;
}

const Ctx = createContext<I18n | null>(null);
const STORE_KEY = "rainpool.lang";

function initialLang(): Lang {
  try {
    const v = localStorage.getItem(STORE_KEY);
    if (v === "en" || v === "ta") return v;
  } catch {
    /* storage may be blocked */
  }
  return typeof navigator !== "undefined" && navigator.language?.startsWith("ta") ? "ta" : "en";
}

export function I18nProvider({ children }: { children: ReactNode }) {
  const [lang, setLangState] = useState<Lang>(initialLang);
  const setLang = useCallback((l: Lang) => {
    setLangState(l);
    try {
      localStorage.setItem(STORE_KEY, l);
    } catch {
      /* ignore */
    }
  }, []);
  useEffect(() => {
    document.documentElement.lang = lang;
  }, [lang]);
  const value = useMemo<I18n>(
    () => ({
      lang,
      setLang,
      t: (key, vars) => translate(lang, key, vars),
      tx: (key, fallback) => translateMaybe(lang, key, fallback),
    }),
    [lang, setLang],
  );
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useI18n(): I18n {
  const v = useContext(Ctx);
  if (!v) throw new Error("useI18n outside I18nProvider");
  return v;
}

export const strings = { en, ta };
