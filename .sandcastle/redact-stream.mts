// Read stdin and write redacted lines to stdout.
import { createInterface } from "node:readline";
import { redact } from "./redact.mts";

const lines = createInterface({ input: process.stdin, crlfDelay: Infinity });
for await (const line of lines) process.stdout.write(redact(line) + "\n");
