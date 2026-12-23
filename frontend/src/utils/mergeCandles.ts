import type { Candle } from "@/types/market";

export function mergeCandles(history?: Candle[], updates?: Candle[]) {
  if (!history?.length || !updates?.length) return history;
  const result = history.slice();
  for (const candle of updates) {
    const last = result.at(-1)!;
    if (candle.time === last.time) result[result.length - 1] = candle;
    if (candle.time > last.time) result.push(candle);
  }
  return result.slice(-history.length);
}
