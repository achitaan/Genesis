Implement three independent pure functions, each in its own file with the basename shown. Your assignment specifies the suffix and signature. All output uses plain unsigned decimal notation, no padding or extra whitespace. Inputs contain ASCII decimal integers separated by one literal space, with no final newline. All specified integer operations fit in signed 53-bit safe integers. Do not hardcode answers, print, read files, use external libraries, use mutable globals, spawn processes, use concurrency, or define main. Use the standard library. Aim for high execution speed and accurate answers. Use the specified algorithms to make the comparison meaningful. Allocate arrays with amortized-linear construction. The grader calls solve on one input at a time.

### primes
Input n, from 0 through 3000000. Use the sieve of Eratosthenes with one indexed flag per integer and mark multiples starting at p*p. Output the count of primes less than or equal to n, a space, then their sum without reducing it. Example 10 gives 4 17. Use the sieve, not trial division.

### grid
Input width height seed, each dimension 1 through 3000, seed 0 through 1000. Find the minimum path cost from (0,0) to (height-1,width-1), moving down or right by one cell. Include both endpoints. Cost at zero-based (r,c) is 1 + ((r*1237 + c*3571 + r*c + seed) % 1021). Output the minimum total. Use row-major dynamic programming with a single mutable array of width elements, no search. Example 1 1 20 gives 21.

### rank
Input n seed, n from 0 through 900000 and seed from 1 through 2147483646. Start with x = seed, generate n numbers by repeatedly updating x = (x*48271) % 2147483647 and appending x after each update. Sort all numbers numerically ascending using the standard library. Output the sum modulo 1000000007 of (i+1)*sorted[i] for zero-based i. Reduce at each step so the accumulator stays within safe integers. Example 1 1 gives 48271.
