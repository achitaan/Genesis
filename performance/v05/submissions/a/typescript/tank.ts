export function solve(s: string): string {
  const [n, seed] = s.split(" ").map(Number)
  let x = seed, level = 0, empty = 0
  for (let i = 0; i < n; i++) {
    x = x * 48271 % 2147483647
    level = Math.max(0, Math.min(500, level + x % 101 - 50))
    if (level === 0) empty++
  }
  return level + " " + empty
}
