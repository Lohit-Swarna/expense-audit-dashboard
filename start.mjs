import { mount } from "https://cdn.jsdelivr.net/npm/@stlite/browser@1.14.0/build/stlite.js";

const entrypoint = "dashboard/app.py";
const appFiles = [entrypoint, "audit/__init__.py", "audit/engine.py", "run_audit.py", "policy.yaml"];
const files = Object.fromEntries(
  appFiles.map((path) => [path, { url: new URL(path, import.meta.url).href }]),
);

mount(
  {
    entrypoint,
    files,
    requirements: ["pandas", "PyYAML", "Jinja2"],
    streamlitConfig: { "browser.gatherUsageStats": false, "client.toolbarMode": "viewer" },
  },
  document.getElementById("app"),
);
