/** The smallest of 2, 4, 6, 8, 10, 20, 40 … that the longest column fits under; halves stay whole. */
export function axisTop(most: number): number {
  for (let size = 1; ; size *= 10) {
    for (const step of [2, 4, 6, 8, 10]) if (most <= step * size) return step * size;
  }
}
