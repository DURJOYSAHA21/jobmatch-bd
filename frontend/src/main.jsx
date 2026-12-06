import React, { useEffect, useState } from "react";
import ReactDOM from "react-dom/client";

import App from "./App.jsx";
import LegalPage from "./components/LegalPage.jsx";
import SiteFooter from "./components/SiteFooter.jsx";
import "./index.css";

// #/privacy and #/terms: hash links work on any static host without rewrite rules.
function Root() {
  const [hash, setHash] = useState(window.location.hash);
  useEffect(() => {
    const onChange = () => {
      setHash(window.location.hash);
      window.scrollTo(0, 0);
    };
    window.addEventListener("hashchange", onChange);
    return () => window.removeEventListener("hashchange", onChange);
  }, []);
  const page = { "#/privacy": "privacy", "#/terms": "terms" }[hash];
  return (
    <>
      {page ? <LegalPage page={page} /> : <App />}
      <SiteFooter />
    </>
  );
}

ReactDOM.createRoot(document.getElementById("root")).render(
  <React.StrictMode>
    <Root />
  </React.StrictMode>
);
