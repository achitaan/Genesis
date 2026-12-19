export function solve(s: string): string {
    const changes = s.split(" ");
    let balance = 0, minimum = Infinity, first = 0;
    for (let i = 0; i < changes.length; i++) {
        balance += Number(changes[i]);
        if (balance < minimum) {
            minimum = balance;
            first = i;
        }
    }
    return [balance, minimum, first].join(" ");
}
