import { defineConfig } from "astro/config";

export default defineConfig({
  site: "https://pavel-vel.github.io",
  base: "/byznews",
  trailingSlash: "always",
  output: "static",
});
