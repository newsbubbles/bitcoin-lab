// Freeze the original command line. Usage: node export_cli.mjs <legacy checkout> <fixture folder>
// Adds cli.json.gz to an existing fixture folder and its manifest. The checkout must be at the manifest's commit.
import fs from "node:fs"; import path from "node:path"; import zlib from "node:zlib"; import crypto from "node:crypto"; import { execFileSync, spawnSync } from "node:child_process";
const [legacy, outDir] = process.argv.slice(2), file = path.join(outDir, "manifest.json"), manifest = JSON.parse(fs.readFileSync(file, "utf8"));
const git = (...a) => execFileSync("git", ["-C", legacy, ...a], { encoding: "utf8" }).trim();
if (git("rev-parse", "HEAD") !== manifest.commit || git("status", "--porcelain", "--", "src", "scripts")) throw new Error("legacy checkout is not clean at " + manifest.commit);
const small = JSON.stringify({ scenario: { overrides: { days: 2 } } }), calls = [[[]], [["list_operations"]], [["describe_model"]], [["run_scenario", small]], [["run_scenario", "-"], small], [["run_scenario", "-"], ""], [["run_scenario", JSON.stringify({ scenario: { overrides: { foo: 1 } } })]], [["nope"]], [["declare_forecast", "{}"]]];
const cases = calls.map(([argv, stdin]) => { const r = spawnSync(process.execPath, [path.resolve(legacy, "scripts/cli.mjs"), ...argv], { input: stdin ?? "", encoding: "utf8", maxBuffer: 1e8 }); return { argv, stdin: stdin ?? "", code: r.status, stdout: r.stdout, stderr: r.stderr } });
const raw = JSON.stringify(cases), gz = zlib.gzipSync(raw, { level: 9 }); gz[9] = 255; fs.writeFileSync(path.join(outDir, "cli.json.gz"), gz);
manifest.files["cli.json.gz"] = { sha256_uncompressed: crypto.createHash("sha256").update(raw).digest("hex"), bytes: gz.length }; manifest.counts.cli_cases = cases.length;
fs.writeFileSync(file, JSON.stringify(manifest, null, 1) + "\n"); console.log(cases.map(c => [c.argv.join(" ").slice(0, 50), c.code, c.stdout.length, c.stderr.length]));
