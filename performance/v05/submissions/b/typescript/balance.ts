export function solve(s: string): string {
    const changes = s.split(" ");
    let total = 0, minimum = Infinity, index = 0;
    for (let i = 0; i < changes.length; i++) {
        total += Number(changes[i]);
        if (total < minimum) {
            minimum = total;
            index = i;
        }
    }
    return `${total} ${minimum} ${index}`;
}
