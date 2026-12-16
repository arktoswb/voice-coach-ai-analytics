// How values are shown.

const TIMESTAMP = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/;

// A time the browser can read. The pattern alone is not enough: text users
// write, such as "2026-12-16T13:00: error", may start like a time.
export function isTimestamp(value: unknown): value is string {
  return (
    typeof value === "string" && value.length <= 40 && TIMESTAMP.test(value) && !Number.isNaN(Date.parse(value))
  );
}

// Formatting an invalid date throws: show such a value as it is instead.
function formatDate(format: Intl.DateTimeFormat, value: string): string {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : format.format(date);
}

const dateTime = new Intl.DateTimeFormat(undefined, {
  month: "short",
  day: "numeric",
  hour: "2-digit",
  minute: "2-digit",
});
// Days of a time series: its buckets start at midnight UTC
// (bucket_origin in configs/metrics.json), so a day is named in UTC. In the
// viewer's time zone, west of UTC, each would show as the day before.
const dateOnly = new Intl.DateTimeFormat(undefined, { month: "short", day: "numeric", timeZone: "UTC" });
const dateYear = new Intl.DateTimeFormat(undefined, {
  month: "short",
  day: "numeric",
  year: "numeric",
  timeZone: "UTC",
});
const timeOnly = new Intl.DateTimeFormat(undefined, {
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
});

export function formatTime(value: string): string {
  return formatDate(dateTime, value);
}

export function formatClock(value: string): string {
  return formatDate(timeOnly, value);
}

// A time series bucket's day, in UTC. Times of events stay in the viewer's
// time zone: formatTime, formatClock.
export function formatDay(value: string, withYear = false): string {
  return formatDate(withYear ? dateYear : dateOnly, value);
}

export function formatNumber(value: number): string {
  if (Math.abs(value) >= 10_000) {
    return new Intl.NumberFormat(undefined, { notation: "compact", maximumFractionDigits: 1 }).format(
      value,
    );
  }
  return new Intl.NumberFormat(undefined, { maximumFractionDigits: 2 }).format(value);
}

const MILLISECONDS_PER_SECOND = 1000;

// A value of a field in milliseconds, such as a latency, in seconds.
export function formatMilliseconds(ms: number): string {
  return `${formatNumber(ms / MILLISECONDS_PER_SECOND)} s`;
}

export function formatPercent(value: number): string {
  return new Intl.NumberFormat(undefined, { style: "percent", maximumFractionDigits: 1 }).format(
    value,
  );
}

export function formatValue(value: unknown): string {
  if (value === null || value === undefined) {
    return "";
  }
  if (typeof value === "number") {
    return formatNumber(value);
  }
  if (isTimestamp(value)) {
    return formatTime(value);
  }
  if (typeof value === "object") {
    return JSON.stringify(value);
  }
  return String(value);
}

// A span of time, such as 1h 5m or 2m 30s.
export function formatDuration(ms: number): string {
  const seconds = Math.round(ms / 1000);
  if (seconds < 60) {
    return `${seconds}s`;
  }
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) {
    return `${minutes}m ${seconds % 60}s`;
  }
  return `${Math.floor(minutes / 60)}h ${minutes % 60}m`;
}

// The offset of a time from a start, as +m:ss or +h:mm:ss.
export function formatOffset(ms: number): string {
  const total = Math.max(0, Math.round(ms / 1000));
  const hours = Math.floor(total / 3600);
  const minutes = Math.floor((total % 3600) / 60);
  const seconds = String(total % 60).padStart(2, "0");
  return hours > 0
    ? `+${hours}:${String(minutes).padStart(2, "0")}:${seconds}`
    : `+${minutes}:${seconds}`;
}

// How long ago a time was, as a phrase.
// short: units cut to min, h and d, where room is scarce.
export function formatAgo(value: string, now: number, short = false): string {
  const minutes = Math.floor((now - new Date(value).getTime()) / 60_000);
  if (minutes < 1) {
    return "just now";
  }
  if (minutes < 60) {
    return short ? `${minutes} min ago` : `${minutes} minute${minutes === 1 ? "" : "s"} ago`;
  }
  const hours = Math.floor(minutes / 60);
  if (hours < 48) {
    return short ? `${hours} h ago` : `${hours} hour${hours === 1 ? "" : "s"} ago`;
  }
  const days = Math.floor(hours / 24);
  return short ? `${days} d ago` : `${days} days ago`;
}
