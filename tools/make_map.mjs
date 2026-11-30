// Draws the outline map used on the home page and writes site/eu-map.json.
// Run once, or again if the look of the map should change:
//
//   npm install d3-geo topojson-client topojson-simplify world-atlas
//   node tools/make_map.mjs
//
// Country outlines: Natural Earth 1:50m (public domain) via the world-atlas package.
// The site build itself needs none of this; it only reads the JSON.
import { readFileSync, writeFileSync } from "node:fs";
import { createRequire } from "node:module";
import { geoAzimuthalEqualArea, geoPath, geoCentroid } from "d3-geo";
import { feature } from "topojson-client";
import { presimplify, simplify } from "topojson-simplify";

const require = createRequire(import.meta.url);
const EU = {
  "040": "AT", "056": "BE", "100": "BG", "191": "HR", "196": "CY", "203": "CZ", "208": "DK",
  "233": "EE", "246": "FI", "250": "FR", "276": "DE", "300": "GR", "348": "HU", "372": "IE",
  "380": "IT", "428": "LV", "440": "LT", "442": "LU", "470": "MT", "528": "NL", "616": "PL",
  "620": "PT", "642": "RO", "703": "SK", "705": "SI", "724": "ES", "752": "SE",
};
const W = 1000, H = 1040;

let topo = JSON.parse(readFileSync(require.resolve("world-atlas/countries-50m.json"), "utf8"));
topo = simplify(presimplify(topo), 0.0025);
const all = feature(topo, topo.objects.countries).features;

// Keep only the European parts of each state (drops overseas territories and far islands).
const inEurope = ([lon, lat]) => lon > -12 && lon < 36 && lat > 34 && lat < 72;
function europeanPart(f) {
  const polys = f.geometry.type === "Polygon" ? [f.geometry.coordinates] : f.geometry.coordinates;
  const kept = polys.filter((p) => inEurope(geoCentroid({ type: "Polygon", coordinates: p })));
  return { ...f, geometry: { type: "MultiPolygon", coordinates: kept } };
}

const eu = all.filter((f) => EU[String(f.id).padStart(3, "0")]).map(europeanPart);
const others = all.filter((f) => !EU[String(f.id).padStart(3, "0")]);

const projection = geoAzimuthalEqualArea().rotate([-13, -53]).precision(0.3)
  .fitExtent([[40, 40], [W - 40, H - 40]], { type: "FeatureCollection", features: eu })
  .clipExtent([[-1, -1], [W + 1, H + 1]]);
const path = geoPath(projection).digits(1);

const out = { viewBox: `0 0 ${W} ${H}`, eu: {}, label: {}, context: "" };
for (const f of eu) {
  const code = EU[String(f.id).padStart(3, "0")];
  out.eu[code] = path(f);
  const [x, y] = path.centroid(f);
  out.label[code] = [Math.round(x), Math.round(y)];
}
out.context = others.map((f) => path(f)).filter(Boolean).join("");
if (Object.keys(out.eu).length !== 27 || Object.values(out.eu).some((d) => !d)) {
  throw new Error("expected 27 member states with outlines; empty: " + Object.entries(out.eu).filter(([, d]) => !d).map(([c]) => c));
}
const target = new URL("../site/eu-map.json", import.meta.url);
writeFileSync(target, JSON.stringify(out) + "\n");
console.log("states:", Object.keys(out.eu).length, "bytes:", JSON.stringify(out).length);
