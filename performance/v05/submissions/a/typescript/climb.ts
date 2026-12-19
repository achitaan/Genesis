export function solve(s: string): string {
  const heights = s.split(" ")
  let previous = Number(heights[0]), gain = 0, best = -Infinity, first = 0
  for (let i = 1; i < heights.length; i++) {
    const height = Number(heights[i])
    const delta = height - previous
    previous = height
    if (delta > 0) gain += delta
    if (delta > best) {
      best = delta
      first = i - 1
    }
  }
  return [gain, best, first].join(" ")
}
