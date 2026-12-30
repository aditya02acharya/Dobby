// Writes what the web app takes over from the backend: the types of its contract, and for the fixtures the
// gateways it offers. Run it with `npm run codegen`. With --check it writes nothing and fails when a file is
// out of date.

import { execFileSync } from "node:child_process";
import { readFileSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import openapiTS, { astToString } from "openapi-typescript";

const path = (relative: string) => fileURLToPath(new URL(relative, import.meta.url));
const backend = path("../../../backend");

const printedBy = (script: string) =>
  execFileSync("uv", ["run", "--project", backend, "python", path(script)], {
    cwd: backend,
    encoding: "utf8",
    env: { ...process.env, PYTHONPATH: backend },
    maxBuffer: 32 * 1024 * 1024,
  });
const header = (from: string) => `// Generated from ${from} by \`npm run codegen\`. Do not edit.\n\n`;

const types = await openapiTS(printedBy("contract_schema.py"), {
  rootTypes: true,
  rootTypesNoSchemaPrefix: true,
  rootTypesKeepCasing: true,
  defaultNonNullable: false,
});

const files = {
  "src/api/contract.ts": header("backend/dobby/contract") + astToString(types),
  "fixtures/presets.ts":
    `${header("backend/dobby/gateway/presets.py")}import type { GatewayPreset } from "../src/api/contract.ts";\n\n` +
    `export const presets: GatewayPreset[] = ${printedBy("presets.py")};\n`,
};

for (const [file, made] of Object.entries(files)) {
  const target = path(`../../${file}`);
  if (!process.argv.includes("--check")) {
    writeFileSync(target, made);
    console.log(`Wrote ${file}`);
  } else if (readFileSync(target, "utf8") !== made) {
    console.error(`${file} is not what the backend says. Run \`npm run codegen\`.`);
    process.exitCode = 1;
  }
}
