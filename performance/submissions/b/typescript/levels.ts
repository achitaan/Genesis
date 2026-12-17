export function solve(input: string): string {
    const values = input.split(" ");
    const threshold = Number(values[0]);
    let bestStart = -1;
    let bestLength = 0;
    let length = 0;
    let excess = 0;
    for (let i = 1; i < values.length; i++) {
        const delta = Number(values[i]) - threshold;
        if (delta <= 0) {
            length = 0;
            continue;
        }
        excess += delta;
        length++;
        if (length > bestLength) {
            bestLength = length;
            bestStart = i - length;
        }
    }
    return [bestStart, bestLength, excess].join(" ");
}
