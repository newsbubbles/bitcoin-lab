// Freeze the original Lab's answers. Usage: node export_fixtures.mjs <legacy checkout> <output folder>
// The checkout must be at the pinned commit with a clean tree. Run with TZ=UTC. Nothing is written to the checkout.
import fs from "node:fs"; import path from "node:path"; import zlib from "node:zlib"; import crypto from "node:crypto";
import { execFileSync } from "node:child_process"; import { pathToFileURL } from "node:url"; import { cases } from "./cases.mjs";
const COMMIT = "c4fe337e033ad094a84e43df0fec814c4839bcbf";
const [legacy, outDir] = process.argv.slice(2); if (!legacy || !outDir) throw new Error("usage: export_fixtures.mjs <legacy checkout> <output folder>");
const git = (...a) => execFileSync("git", ["-C", legacy, ...a], { encoding: "utf8" }).trim();
if (git("rev-parse", "HEAD") !== COMMIT) throw new Error("legacy checkout is not at " + COMMIT);
if (git("status", "--porcelain", "--", "src")) throw new Error("legacy src is modified");
if (new Date(2026, 0, 1).getTimezoneOffset() !== 0) throw new Error("run with TZ=UTC: the original reads naive timestamps in local time");
const load = f => import(pathToFileURL(path.resolve(legacy, "src", f)).href);
const E = await load("engine.js"), O = await load("ops.js"), A = await load("api.js");
const sha = s => crypto.createHash("sha256").update(s).digest("hex"), written = {};
function write(name, value) { const raw = JSON.stringify(value), gz = zlib.gzipSync(raw, { level: 9 }); gz[9] = 255; fs.writeFileSync(path.join(outDir, name), gz); written[name] = { sha256_uncompressed: sha(raw), bytes: gz.length } }
const bits = x => { const b = Buffer.alloc(8); b.writeDoubleBE(x); return b.toString("hex") };
// 1. Trajectories. Full rows for every preset at four seeds; a digest of every row for the wider grid.
const run = (q, days) => E.simulate({ ...E.def, ...q }, days), SEEDS = [1, 42, 333, 999];
write("trajectories_presets.json.gz", Object.entries(E.presets).flatMap(([preset, p]) => SEEDS.map(seed => ({ id: `${preset}/seed-${seed}`, params: { ...E.def, ...p.values, seed }, days: 60, rows: run({ ...p.values, seed }, 60) }))));
const specs = [...E.definitions.flatMap(g => g[1]), ...E.initDefs], wide = [];
const digest = (id, q, days) => { const params = { ...E.def, ...q }, rows = E.simulate(params, days); wide.push({ id, params, days, row_sha256: rows.map(r => sha(JSON.stringify(r)).slice(0, 16)), final: rows.at(-1) }) };
for (const [p, v] of Object.entries(E.presets)) for (let seed = 1; seed <= 999; seed += 111) digest(`preset/${p}/seed-${seed}`, { ...v.values, seed }, 180);
for (const [k, , min, max] of specs) if (k !== "days") for (const v of [min, max]) for (const p of ["neutral", "cascade"]) digest(`edge/${p}/${k}=${v}`, { ...E.presets[p].values, [k]: v }, 45);
const pick = E.rng(20261228), ints = ["seed", "issuance", "rotation", "deposit"];
for (let i = 0; i < 300; i++) { const q = {}; for (const [k, , min, max] of specs) { if (k === "days") continue; const u = pick(), corner = pick(); let v = corner < .15 ? min : corner < .3 ? max : min + (max - min) * u; if (ints.includes(k)) v = Math.round(v); q[k] = v } digest(`random/${i}`, q, 60) }
for (const [id, q] of Object.entries({ dealer_exhausted: { etf: 600, treasury: 300, price0: 10000, rc0: 10000, noise: 0, feedback: 0, miner: 0, depth: 5000 }, everything_sold: { retail: -600, etf: -600, treasury: -300, sticky: -300, depth: 25, liquidity: 10, price0: 10000, rc0: 10000, noise: 0, feedback: 10, shock: -100 }, liquidation_without_hedge: { retail: -600, depth: 25, lev: 30, noise: 0, miner: 0, feedback: 0, hedge: 0 }, otc_reversed_until_empty: { otc: -600, leak: 100, price0: 10000, rc0: 10000, noise: 0, miner: 0, issuance: 0 }, custody_drained: { deposit: -30000, ex0: .5 }, short_melt_up: { long: 1000, short: 1000, net0: 10, lev: 30, hedge: 100, etf: 600, depth: 25 } })) digest(`stress/${id}`, q, 180);
write("trajectories_wide.json.gz", wide);
// 2. Operations: the exact response text of every case, or the exact error.
const answer = (name, args) => { try { return { ok: true, text: JSON.stringify(O.executeOperation(name, args)) } } catch (e) { return { ok: false, text: JSON.stringify(O.errorJSON(e)) } } };
const describe = O.executeOperation("describe_model"), opCases = cases(O.executeOperation, E.presets, describe.metrics);
write("operations.json.gz", opCases.map(([id, operation, args]) => ({ id, operation, args, ...answer(operation, args) })));
write("contracts.json.gz", { list_operations: JSON.stringify(O.listOperations()), describe_model: JSON.stringify(describe), list_relationships: JSON.stringify(O.executeOperation("list_relationships")) });
// 3. Transports.
const log = console.log, http = []; console.log = () => { };
const j = (id, method, params) => ({ jsonrpc: "2.0", id, method, ...(params ? { params } : {}) });
const requests = [["GET", "/api/v1/describe"], ["POST", "/api/v1/describe", {}], ["GET", "/api/v1/run"], ["POST", "/api/v1/run", { scenario: { overrides: { days: 2 } } }], ["POST", "/api/v1/run", ""], ["POST", "/api/v1/run", "{bad"], ["POST", "/api/v1/run", "[]"], ["POST", "/api/v1/run", " ".repeat(100001)], ["POST", "/api/v1/run", { scenario: { overrides: { foo: 1 } } }], ["GET", "/api/v1/relationships"], ["GET", "/api/v1/invariants"], ["POST", "/api/v1/compare", { a: { preset: "otc" }, b: { preset: "otc", overrides: { leak: 50 } }, seeds: [1, 2, 3] }], ["GET", "/nope"], ["GET", "/mcp"], ["POST", "/mcp", j(1, "initialize", { protocolVersion: "2025-06-18" })], ["POST", "/mcp", j(2, "initialize")], ["POST", "/mcp", j(3, "ping")], ["POST", "/mcp", j("four", "tools/list")], ["POST", "/mcp", j(5, "server/discover")], ["POST", "/mcp", j(6, "resources/list")], ["POST", "/mcp", { jsonrpc: "2.0", method: "notifications/initialized" }], ["POST", "/mcp", j(7, "tools/call", { name: "run_scenario", arguments: { scenario: { overrides: { days: 2 } }, include_path: false } })], ["POST", "/mcp", j(8, "tools/call", { name: "compare_scenarios", arguments: { a: { overrides: { days: 5 } }, b: { overrides: { days: 6 } }, seeds: [1] } })], ["POST", "/mcp", j(9, "tools/call", { name: "nope" })], ["POST", "/mcp", "{bad"]];
for (const [method, url, body] of requests) { const text = body === undefined ? undefined : typeof body === "string" ? body : JSON.stringify(body), r = await A.handler(new Request("http://lab.test" + url, { method, body: text })); http.push({ method, path: url, body: text ?? null, status: r.status, content_type: r.headers.get("content-type"), allow: r.headers.get("allow"), fingerprint: r.headers.get("x-lab-input-fingerprint"), text: await r.text() }) }
console.log = log; write("http.json.gz", http);
// 4. The arithmetic and text rules under it: Math, number formatting, fingerprints, dates.
const r = E.rng(7), math = { exp: [], log: [], pow: [], square: [] };
const xs = [0, 1, -1, .5, -.5, 1e-9, -1e-9, .3465735, .34657359, 1.0397, 709.78, 709.79, -745.1, -745.2, -708.5, 1e-300, 2 ** -28, 2 ** -29];
for (let i = 0; i < 3000; i++) xs.push((r() - .5) * [2e-3, .5, 2, 40, 1400][i % 5]);
for (const x of xs) math.exp.push([bits(x), bits(Math.exp(x))]);
const ys = [1, 2, .5, 1e-310, 5e-324, 1.7976931348623157e308, .99999, 1.00001, Math.SQRT2, Math.SQRT1_2, 0, -1]; for (let i = 0; i < 3000; i++) ys.push(i % 3 ? r() * 10 ** (i % 17) : 1 + (r() - .5) * 2 ** -(i % 40)); for (const y of ys) math.log.push([bits(y), bits(Math.log(y))]);
const bases = [0, -0, 1, -1, 2, -2, .5, -.5, 10, 1e300, 1e-300, 5e-324, -8, 3], exps = [0, 1, -1, 2, 3, -3, .5, -.5, 1 / 3, 1074, -1074, 1e10, 1.5, 2.5, 1e300]; for (const a of bases) for (const b of exps) math.pow.push([bits(a), bits(b), bits(a ** b)]);
for (let i = 0; i < 4000; i++) { const a = i % 4 === 3 ? -(r() * 50) : r() * 10 ** (i % 9), b = i % 4 === 3 ? Math.round((r() - .5) * 20) : (r() - .5) * [2, 6, 40][i % 3]; math.pow.push([bits(a), bits(b), bits(a ** b)]) }
const sq = new Function("x", "return x**2"); for (let i = 0; i < 2000; i++) { const a = (r() - .5) * 10 ** (i % 12 - 4); math.square.push([bits(a), bits(sq(a))]) }
write("math.json.gz", math);
const nums = [0, -0, 1, -1, 1e21, 1e20, 123456789012345680000, 1e-6, 1e-7, 1.5e-7, -1.5e300, .1, 1 / 3, 5e-324, 1.7976931348623157e308, 100, 4503599627370496.5, 9007199254740993, 1e16, 123e-20, 0.000001234]; for (let i = 0; i < 1000; i++) nums.push((r() - .5) * 10 ** (Math.floor(r() * 60) - 30));
const things = [null, true, "", "abc", "\u00e9\u20ac", "\ud83d\ude00", "\ud83d\ude01", "\ud800", "a\"\\/\b\f\n\r\t\u0001\u007f\u2028", [], {}, { b: 1, a: [1, { z: null, y: "x" }] }, { 10: 1, 9: 2, a: 3, "01": 4 }, { "\uffff": 1, "\ud83d\ude00": 2 }, 1e21];
const dates = ["2026", "2026-12", "2026-12-25", "2026-12-25T12:00", "2026-12-25T12:00Z", "2026-12-25T12:00:00", "2026-12-25T12:00:00Z", "2026-12-25T12:00:00.1Z", "2026-12-25T12:00:00.123Z", "2026-12-25T12:00:00.123456789Z", "2026-12-25T12:00:00.9999Z", "2026-12-25T12:00:00+05:30", "2026-12-25T12:00:00-08:00", "2026-12-25T24:00:00Z", "2026-12-25T24:00:01Z", "2026-12-25T23:59:60Z", "2026-02-29", "2024-02-29", "2026-02-30", "2026-02-31", "2026-04-31", "2026-13-01", "2026-00-01", "2026-01-00", "2026-01-32", "+002026-12-25", "-000001-01-01", "-000000-01-01", "+275760-09-13", "+275760-09-14", "0000-01-01", "0099-01-01", "2026-12-25T12:00:00+24:00", "2026-12-25T12:00:00+23:59", "2026-12-25T12:60:00Z", "2026-12-25T12", "2026T12:00Z", "2026-12T12:00Z", "", " ", "nope", "2026-12-25Z", "2026-12-25T", "2026-12-25T12:00:00.Z",
  // Accepted by V8 but not ISO 8601: recorded as declared difference D-1.
  "2026-12-25 12:00:00", "2026-12-25 12:00:00Z", "Dec 25 2026", "25 December 2026 12:00 UTC", "12/25/2026", "2026/12/25", "2026-1-5", "2026-12-25T12:00:00+0530", "2026-12-25t12:00:00z", " 2026-12-25", "2026-12-25 ", "1", "20261225", "Fri, 25 Dec 2026 12:00:00 GMT"];
write("text.json.gz", { numbers: nums.map(x => [bits(x), String(x)]), json: things.map(x => ({ value: JSON.stringify(x), stable_fingerprint: O.fingerprint(x) })), dates: dates.map(s => { const t = Date.parse(s); return [s, Number.isFinite(t) ? t : null, Number.isFinite(t) ? new Date(t).toISOString() : null] }), rng: [1, 42, 999, 131 + 10000].map(seed => { const g = E.rng(seed); return [seed, Array.from({ length: 50 }, () => g())] }) });
fs.writeFileSync(path.join(outDir, "manifest.json"), JSON.stringify({ source: "https://github.com/newsbubbles/bitcoin-systems-lab", commit: COMMIT, legacy_version: O.VERSION, node: process.version, v8: process.versions.v8, files: written, counts: { preset_trajectories: 36, wide_trajectories: wide.length, operation_cases: opCases.length, http_cases: http.length } }, null, 1) + "\n");
console.log(JSON.stringify({ wide: wide.length, ops: opCases.length, http: http.length, written }, null, 1));
