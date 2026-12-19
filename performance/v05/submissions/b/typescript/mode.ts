export function solve(s: string): string {
    const counts = new Map<string, number>();
    let best = "", frequency = 0;
    for (const word of s.split(" ")) {
        const count = (counts.get(word) ?? 0) + 1;
        counts.set(word, count);
        if (count > frequency || (count === frequency && word < best)) {
            best = word;
            frequency = count;
        }
    }
    return `${best} ${frequency}`;
}
