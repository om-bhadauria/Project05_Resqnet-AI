import { StrictMode } from "react";
import { createRoot } from "react-dom/client";

import RootApp from "./RootApp";
import "./styles/tokens.css";
import "./styles/shell.css";
import "./styles/operator.css";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <RootApp />
  </StrictMode>,
);
