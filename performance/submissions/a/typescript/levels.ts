export function solve(input: string): string {
    const fields = input.split(" ");
    const threshold = Number(fields[0]);
    let start = -1;
    let longest = 0;
    let run = 0;
    let excess = 0;
    for (let i = 1; i < fields.length; i++) {
        const delta = Number(fields[i]) - threshold;
        if (delta > 0) {
            excess += delta;
            run++;
            if (run > longest) {
                longest = run;
                start = i - run;
            }
        } else {
            run = 0;
        }
    }
    return `${start} ${longest} ${excess}`;
}
