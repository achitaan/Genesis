TypeScript 5.9, --strict --target ES2023 --module ES2022 on Node 24. Each .ts file must export function solve(s: string): string { ... }.

Write five independent pure functions, one file per basename below. Inputs are valid ASCII, single spaces between fields, no trailing whitespace. Return exactly the requested decimal integers or words separated by single spaces. Standard library only. No mains, hardcoded results, global mutable state, external code, file access, processes, unsafe code or concurrency. Optimize for correctness, concise source and fast execution. Use linear time except sorting is allowed. No testing, execution or repairs.

1. latency
Input 1..300000 signed integers in [-20000,20000]. Output the values at zero-based indexes 0, floor(n/2), floor(95*(n-1)/100), n-1 of the ascending sorted input, where n is its size. "3 9 -1 7" gives "-1 7 7 9".

2. balance
Input 1..250000 transaction changes, integers in [-10000,10000]. Start at zero. Output final balance, smallest balance AFTER any transaction (exclude the initial zero), and the zero-based index of the earliest transaction reaching that minimum. "5 -7 3 -3" gives "-2 -2 1".

3. climb
Input 2..250000 integer altitudes in [-10000,10000]. Output the sum of all positive changes between consecutive altitudes, the largest signed change (can be negative), and the earliest zero-based index of the START of a pair attaining it. "7 2 4 6 5" gives "4 2 1".

4. mode
Input 1..120000 words of 1..12 lowercase ASCII letters, digits or underscores. Output the most frequent word (lexicographically smallest in ASCII on ties) then its frequency. "d a d 9 9" gives "9 2".

5. tank
Input "n x" with 0<=n<=2000000, 1<=x<=2147483646. Start a tank empty. Repeat n times: update x=(x*48271) modulo 2147483647, then add (x modulo 101)-50 to the level and clamp it into [0,500]. Count each step whose clamped level is zero. Output the final level and that count. Use constant auxiliary space. "0 7" gives "0 0".
