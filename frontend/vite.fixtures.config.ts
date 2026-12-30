import { mergeConfig } from "vite";
import { fixtureServer } from "./fixtures/server.ts";
import product from "./vite.config.ts";

/** The web app with /api answered from fixtures/. A file of its own, so that no build of the product can contain them. */
export default mergeConfig(product, { plugins: [fixtureServer()] });
