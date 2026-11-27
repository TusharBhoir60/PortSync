const localDateTimeFormatter = new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' })

/** Format an ISO API timestamp in the browser's local timezone without changing its source value. */
export function formatLocalDateTime(value: string | null): string {
  if (value === null) return 'Not recorded'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return 'Invalid date/time'
  return localDateTimeFormatter.format(date)
}
