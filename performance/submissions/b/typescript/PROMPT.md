TypeScript 5.9, --strict --target ES2023 --module ES2022 on Node 24. Each .ts file must export function solve(input: string): string { ... }.

Write four independent pure functions in separate files with the following basenames. Use your assigned language and signature. Only standard library operations. No main, global mutable state, external code, file or process access, unsafe code, concurrency, or hardcoded results. No code execution, testing, or repairs. Return precisely the strings shown, without extra whitespace. Inputs are valid ASCII with no trailing whitespace. Space means exactly one ordinary space. All numbers are decimal. Arithmetic stays in the safe signed 53-bit range except that the digest uses explicit unsigned 32-bit operations. Aim for correctness and efficient execution. Use linear time, apart from sorting distinct keys in stock.

1. levels
The first space-separated integer is a threshold from -100 through 100. The remaining 1 to 100000 integers are measurements in the same range. Find the longest contiguous run of measurements STRICTLY ABOVE the threshold, choosing the earliest if tied. Output three space-separated integers: zero-based start among measurements (-1 if no run), length (0 if none), and sum of positive excesses above threshold across ALL measurements. Example "3 1 4 5 3 9 5" returns "1 2 11".

2. stock
One to 50000 lines separated by LF. Each line is a key, a space, and a quantity change from -100 to 100 with no plus signs. Keys are nonempty strings of 1 to 12 lowercase ASCII letters, underscores or digits. Start each key at zero. If a change would make its balance negative, reject the change and count one rejection. Keep every key even when rejected or at zero. Output the total rejection count, then for every distinct key in ascending ASCII lexicographic order append a space followed by key=value. Example "z -1\na 2\nz 1\na -3" returns "2 a=2 z=1".

3. digest
Input is "n seed" where 0 <= n <= 4000000 and 0 <= seed <= 4294967295. Start x=seed. Repeat n times in strict sequence, each assignment retaining only the low 32 bits: x = x XOR (x shifted left by 13), then x = x XOR (x shifted right logically by 17), then x = x XOR (x shifted left by 5). Return final x as unsigned decimal. Example "3 1" returns "2647435461".

4. schedule
Input is "n seed" where 0 <= n <= 2000000 and 1 <= seed <= 2147483646. Generate n job values in order. Start x=seed, update x=(x*16807) modulo 2147483647 BEFORE each job, then the job's value is x modulo 31. Select a subset of jobs with no two consecutive positions. Maximize total value and break ties by selecting MORE jobs, including zero-valued jobs when helpful. Return "total count". Empty input sequence gives "0 0". Use O(1) auxiliary space. Example "1 1" returns "5 1".
