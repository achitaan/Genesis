export function solve(s: string): string {
  const counts = new Map<string, number>()
  let winner = "", best = 0
  for (const word of s.split(" ")) {
    const count = (counts.get(word) ?? 0) + 1
    counts.set(word, count)
    if (count > best || (count === best && word < winner)) {
      winner = word
      best = count
    }
  }
  return winner + " " + best
}
