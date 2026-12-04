import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "./styles.css";
import { App } from "./App";
import { connect } from "./store";

try {
  const t = new URLSearchParams(location.search).get("theme") ?? localStorage.getItem("shpa-theme");
  if (t) document.documentElement.dataset.theme = t;
} catch { /* storage unavailable */ }

connect();
createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);


