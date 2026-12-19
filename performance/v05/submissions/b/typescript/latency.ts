export function solve(s: string): string {
    const values = s.split(" ");
    const n = values.length;
    const counts = new Uint32Array(40001);
    for (const value of values) counts[Number(value) + 20000]++;

    function select(rank: number): number {
        let i = 0;
        while (rank >= counts[i]) rank -= counts[i++];
        return i - 20000;
    }

    return [0, Math.floor(n / 2), Math.floor(95 * (n - 1) / 100), n - 1]
        .map(select).join(" ");
}
