import React, { lazy, Suspense } from "react";
import ReactDOM from "react-dom/client";
import { HashRouter, Route, Routes } from "react-router-dom";
import { Layout } from "./components/Layout";
import { Skeleton } from "./components/ui";
import "./index.css";
import { I18nProvider } from "./lib/i18n";

// Route-level code splitting keeps the first load small on cheap phones.
const Dashboard = lazy(() => import("./pages/Dashboard").then((m) => ({ default: m.Dashboard })));
const Alerts = lazy(() => import("./pages/Alerts").then((m) => ({ default: m.Alerts })));
const Policy = lazy(() => import("./pages/Policy").then((m) => ({ default: m.Policy })));
const Payouts = lazy(() => import("./pages/Payouts").then((m) => ({ default: m.Payouts })));
const EventDetail = lazy(() => import("./pages/EventDetail").then((m) => ({ default: m.EventDetail })));
const Demo = lazy(() => import("./pages/Demo").then((m) => ({ default: m.Demo })));

// HashRouter: deep links work the same in the browser and in the Capacitor WebView.
ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <I18nProvider>
      <HashRouter>
        <Layout>
          <Suspense fallback={<Skeleton className="h-64" />}>
          <Routes>
            <Route path="/" element={<Dashboard />} />
            <Route path="/alerts" element={<Alerts />} />
            <Route path="/policy" element={<Policy />} />
            <Route path="/payouts" element={<Payouts />} />
            <Route path="/events/:id" element={<EventDetail />} />
            <Route path="/demo" element={<Demo />} />
            <Route path="*" element={<Dashboard />} />
          </Routes>
          </Suspense>
        </Layout>
      </HashRouter>
    </I18nProvider>
  </React.StrictMode>,
);
