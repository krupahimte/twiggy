/** Formats whole rupees without decimals: ₹1,20,000, but ₹99.50. */
export function rupees(paise: number): string {
  return new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: "INR",
    minimumFractionDigits: paise % 100 === 0 ? 0 : 2,
  }).format(paise / 100);
}

export function day(iso: string): string {
  return new Intl.DateTimeFormat("en-IN", { dateStyle: "medium" }).format(new Date(iso));
}

export function time(date: Date): string {
  return new Intl.DateTimeFormat("en-IN", { timeStyle: "short" }).format(date);
}

/** The time left, such as "1h 29m". Null once it is over. */
export function timeLeft(until: string, now: number): string | null {
  const minutes = Math.ceil((new Date(until).getTime() - now) / 60_000);
  if (minutes <= 0) return null;
  const hours = Math.floor(minutes / 60);
  return hours ? `${hours}h ${minutes % 60}m` : `${minutes}m`;
}

const MAX_PAISE = 2_147_483_647;

/** Reads an amount in whole rupees, or returns null if it is not one the API accepts. */
export function toPaise(text: string): number | null {
  const digits = text.replace(/[₹,\s]/g, "");
  if (!/^\d+$/.test(digits)) return null;
  const paise = Number(digits) * 100;
  return paise <= MAX_PAISE ? paise : null;
}
