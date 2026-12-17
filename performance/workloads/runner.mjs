import {readFileSync} from 'node:fs';
import {pathToFileURL} from 'node:url';

const {solve} = await import(pathToFileURL(process.argv[2]).href);
const inputs = JSON.parse(readFileSync(0, 'utf8'));
const start = performance.now();
const rows = inputs.map(input => {
    try {
        const output = solve(input);
        if (typeof output !== "string") throw new TypeError("solve must return a string");
        return {output};
    } catch (error) {
        return {error: String(error)};
    }
});
const ms = Math.round((performance.now() - start) * 100) / 100;
process.stdout.write(JSON.stringify({ms, rows}));
