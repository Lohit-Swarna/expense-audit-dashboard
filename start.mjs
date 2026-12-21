const startup = document.getElementById("startup");
const status = document.getElementById("startup-status");
const retry = document.getElementById("retry");
const app = document.getElementById("app");
const revision = new URL(import.meta.url).search;
const entrypoint = "dashboard/app.py";
const appFiles = [entrypoint, "audit/__init__.py", "audit/engine.py", "run_audit.py", "policy.yaml"];
const files = Object.fromEntries(
  appFiles.map((path) => [path, { url: new URL(path + revision, import.meta.url).href }]),
);

function showStartupError(error) {
  console.error("NorthStar Expense Audit failed to start", error);
  status.textContent = "The dashboard could not start. Reload the page to try again.";
  retry.hidden = false;
}

startup.hidden = false;
retry.addEventListener("click", () => window.location.reload());

try {
  const { mount } = await import("https://cdn.jsdelivr.net/npm/@stlite/browser@1.14.0/build/stlite.js");
  const { _kernel } = mount(
    {
      entrypoint,
      files,
      requirements: ["pandas", "PyYAML", "Jinja2"],
      streamlitConfig: { "browser.gatherUsageStats": false, "client.toolbarMode": "viewer" },
    },
    app,
  );
  _kernel.addEventListener("loadError", (event) => showStartupError(event.detail));
  _kernel.addEventListener("loadFinished", () => { startup.hidden = true; }, { once: true });
} catch (error) {
  showStartupError(error);
}
