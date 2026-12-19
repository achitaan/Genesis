export function solve(s: string): string {
    const fields = s.split(" ");
    const n = fields.length;
    const counts = new Uint32Array(40001);
    for (const field of fields) counts[Number(field) + 20000]++;

    const ranks = [0, Math.floor(n / 2), Math.floor(95 * (n - 1) / 100), n - 1];
    let end = 0;
    let bin = -1;
    return ranks.map(rank => {
        while (end <= rank) end += counts[++bin];
        return bin - 20000;
    }).join(" ");
}
