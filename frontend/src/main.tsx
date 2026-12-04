import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "./index.css";
import { AppProvider } from "./state";
import { HealthProvider } from "./lib/health";
import { App } from "./App";

createRoot(document.getElementById("root")!).render(
  <StrictMode><AppProvider><HealthProvider><App /></HealthProvider></AppProvider></StrictMode>,
);
