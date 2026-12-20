import type { FreshnessState, TransferBand } from '../types';

export function formatIstTime(iso: string | null | undefined): string {
  if (!iso) return '—';
  const match = iso.match(/T(\d{2}:\d{2})/);
  return match ? match[1] : iso;
}

export function formatIstDateTime(iso: string | null | undefined, showDate = false): string {
  if (!iso) return '—';
  const match = iso.match(/^(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2})/);
  if (!match) return iso;
  if (!showDate) return match[2];
  return `${match[1]} · ${match[2]} IST`;
}

export function formatTimeRange(
  earliest: string | null | undefined,
  latest: string | null | undefined,
): string {
  if (!earliest || !latest) return 'Unavailable';
  const a = formatIstTime(earliest);
  const b = formatIstTime(latest);
  return a === b ? a : `${a}–${b}`;
}

export function formatMargin(margin: number | null | undefined): string {
  if (margin === null || margin === undefined) return 'Unknown';
  if (margin > 0) return `+${margin} min`;
  if (margin === 0) return '0 min';
  return `${margin} min`;
}

export function formatTransferCategory(band: TransferBand): string {
  switch (band.category) {
    case 'same_platform':
      return 'Same platform';
    case 'nearby_known':
      return 'Nearby platforms';
    case 'long_crossing':
      return 'Longer crossing';
    case 'unknown_platform':
      return 'Unknown platform fallback';
  }
}

export function formatFreshnessLabel(
  state: FreshnessState,
  ageMinutes: number | null,
  wideningMinutes: number,
): string {
  if (state === 'fresh') {
    return ageMinutes !== null ? `Fresh · ${ageMinutes} min ago` : 'Fresh';
  }
  if (state === 'stale') {
    const widenNote = wideningMinutes > 0 ? ` (+${wideningMinutes}m late widening)` : '';
    return `Overdue · ${ageMinutes ?? '?'} min ago${widenNote}`;
  }
  if (state === 'expired') {
    return `Expired · ${ageMinutes ?? '>25'} min old`;
  }
  return 'No credible observation';
}

export function toMinutesOfDay(iso: string | null | undefined): number | null {
  if (!iso) return null;
  const match = iso.match(/T(\d{2}):(\d{2})/);
  if (!match) return null;
  return Number(match[1]) * 60 + Number(match[2]);
}

export function formatBasis(basis: string): string {
  switch (basis) {
    case 'scheduled_assumption':
      return 'Scheduled assumption';
    case 'observed_estimate':
      return 'Observed estimate';
    case 'actual_departed':
      return 'Departed';
    case 'cancelled':
      return 'Cancelled';
    default:
      return basis;
  }
}
