export function solve(input: string): string {
    const balances = new Map<string, number>();
    let rejected = 0;
    for (const line of input.split("\n")) {
        const [key, change] = line.split(" ");
        const previous = balances.get(key) ?? 0;
        const next = previous + Number(change);
        if (next < 0) {
            rejected++;
            balances.set(key, previous);
        } else {
            balances.set(key, next);
        }
    }
    const result = [String(rejected)];
    for (const key of Array.from(balances.keys()).sort()) {
        result.push(key + "=" + balances.get(key));
    }
    return result.join(" ");
}
