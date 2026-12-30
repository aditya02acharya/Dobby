// Writes src/api/contract.ts from the backend's contract. Run it with `npm run codegen`.

import { execFileSync } from "node:child_process";
import { writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import openapiTS, { astToString } from "openapi-typescript";

const here = fileURLToPath(new URL(".", import.meta.url));
const backend = fileURLToPath(new URL("../../../backend", import.meta.url));
const target = fileURLToPath(new URL("../../src/api/contract.ts", import.meta.url));

const document = execFileSync("uv", ["run", "--project", backend, "python", `${here}contract_schema.py`], {
  cwd: backend,
  encoding: "utf8",
  env: { ...process.env, PYTHONPATH: backend },
  maxBuffer: 32 * 1024 * 1024,
});

const tree = await openapiTS(document, {
  rootTypes: true,
  rootTypesNoSchemaPrefix: true,
  rootTypesKeepCasing: true,
  defaultNonNullable: false,
});
const header = "// Generated from backend/dobby/contract by `npm run codegen`. Do not edit.\n\n";
writeFileSync(target, header + astToString(tree));
console.log(`Wrote ${target}`);
