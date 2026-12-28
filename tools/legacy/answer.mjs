// Answer operation calls with the original. Usage: node answer.mjs <legacy checkout> <calls.json> <answers.json>
import fs from "node:fs"; import path from "node:path"; import { pathToFileURL } from "node:url";
const [legacy, source, target] = process.argv.slice(2);
const { executeOperation, errorJSON } = await import(pathToFileURL(path.resolve(legacy, "src/ops.js")).href);
const answer = ([name, args]) => { try { return [true, JSON.stringify(executeOperation(name, args))] } catch (e) { return [false, JSON.stringify(errorJSON(e))] } };
fs.writeFileSync(target, JSON.stringify(JSON.parse(fs.readFileSync(source, "utf8")).map(answer)));
