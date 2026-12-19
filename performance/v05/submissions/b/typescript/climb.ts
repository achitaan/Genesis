export function solve(s: string): string {
    const heights = s.split(" ");
    let previous = Number(heights[0]);
    let ascent = 0, largest = -Infinity, index = 0;
    for (let i = 1; i < heights.length; i++) {
        const current = Number(heights[i]);
        const change = current - previous;
        previous = current;
        if (change > 0) ascent += change;
        if (change > largest) {
            largest = change;
            index = i - 1;
        }
    }
    return `${ascent} ${largest} ${index}`;
}
