import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "@fontsource-variable/schibsted-grotesk";
import "@fontsource-variable/mona-sans";
import "@fontsource/ibm-plex-mono/400.css";
import "@fontsource/ibm-plex-mono/500.css";
import "@fontsource-variable/noto-sans-devanagari";
import { App } from "./App";
import "./styles.css";

const savedTheme = window.localStorage.getItem("worklet-theme") === "light" ? "light" : "dark";
document.documentElement.dataset.theme = savedTheme;

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App />
  </StrictMode>
);
