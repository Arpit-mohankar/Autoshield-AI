const inr = new Intl.NumberFormat('en-IN', {
  style: 'currency',
  currency: 'INR',
  maximumFractionDigits: 0,
})

/** 520000 -> "₹5,20,000" (Indian digit grouping). */
export function formatINR(value: number): string {
  return inr.format(value)
}

export const MAX_IMAGE_MB = 5
export const ACCEPTED_IMAGE_TYPES = ['image/jpeg', 'image/png', 'image/webp']

/** Client-side check before upload; the server re-validates the real file type. */
export function validateImage(file: File): string | null {
  if (!ACCEPTED_IMAGE_TYPES.includes(file.type)) return 'Please attach a JPEG, PNG or WebP photo.'
  if (file.size > MAX_IMAGE_MB * 1024 * 1024) return `Photos must be ${MAX_IMAGE_MB} MB or less.`
  return null
}
