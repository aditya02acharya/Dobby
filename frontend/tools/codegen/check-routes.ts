import { execFileSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import { routes } from "../../fixtures/routes.ts";

// Compares the routes that the fixtures answer, which are the ones the web app calls, with those
// the backend really has. Run with `npm run check:api`.

const backend = fileURLToPath(new URL("../../../backend", import.meta.url));
const printed = execFileSync("uv", ["run", "python", "-m", "dobby.main", "openapi"], { cwd: backend, encoding: "utf8" });
const { paths } = JSON.parse(printed) as { paths: Record<string, Record<string, unknown>> };

/** Names of parameters differ on the two sides, so only their places count. */
const shape = (path: string) => path.replace(/\{[^}]+:path\}|\*$/g, "*").replace(/:\w+|\{\w+\}/g, "{}");

const served = new Set(
  Object.entries(paths).flatMap(([path, methods]) =>
    Object.keys(methods).map((method) => `${method.toUpperCase()} ${shape(path.replace(/^\/api/, ""))}`),
  ),
);
const expected = new Set(Object.keys(routes).map(shape));
// These two are not called through the typed client.
const known = new Set(["GET /events", "POST /hooks/{}"]);

const missing = [...expected].filter((route) => !served.has(route) && !served.has(route.replace(/\*$/, "{}")));
const unused = [...served].filter((route) => !expected.has(route) && !expected.has(route.replace(/\{\}$/, "*")) && !known.has(route));

console.log(missing.length > 0 ? `The backend does not have:\n  ${missing.join("\n  ")}` : "The backend has every route the web app calls.");
if (unused.length > 0) console.log(`The web app does not use:\n  ${unused.join("\n  ")}`);
process.exitCode = missing.length > 0 ? 1 : 0;
