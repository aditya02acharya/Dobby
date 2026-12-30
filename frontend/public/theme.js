// Runs before the page is drawn, so that a chosen theme does not flash. See src/app/theme.ts.
try {
  const theme = localStorage.getItem("dobby-theme");
  if (theme === "light" || theme === "dark") document.documentElement.dataset.theme = theme;
} catch {
  // Storage can be blocked. The page then follows the system.
}
