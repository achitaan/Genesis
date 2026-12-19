export function solve(s: string): string {
  const counts = new Uint32Array(40001)
  const values = s.split(" ")
  for (const value of values) counts[Number(value) + 20000]++
  const n = values.length
  const ranks = [0, Math.floor(n / 2), Math.floor(95 * (n - 1) / 100), n - 1]
  return ranks.map(rank => {
    for (let i = 0; i < counts.length; i++) {
      if (rank < counts[i]) return i - 20000
      rank -= counts[i]
    }
    throw new Error("Invalid rank")
  }).join(" ")
}
