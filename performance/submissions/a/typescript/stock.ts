export function solve(input: string): string {
    const balances = new Map<string, number>();
    let rejected = 0;
    for (const line of input.split("\n")) {
        const [key, change] = line.split(" ");
        const old = balances.get(key) ?? 0;
        const next = old + Number(change);
        if (next < 0) {
            rejected++;
            balances.set(key, old);
        } else {
            balances.set(key, next);
        }
    }
    const output = [String(rejected)];
    for (const key of Array.from(balances.keys()).sort()) {
        output.push(`${key}=${balances.get(key)}`);
    }
    return output.join(" ");
}
