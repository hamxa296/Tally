import { CalendarDays, X } from 'lucide-react';

const TZ = 'Asia/Karachi';

/** YYYY-MM-DD for today + n days, in Pakistan time. */
export const isoIn = (n: number) => new Date(Date.now() + n * 86_400_000).toLocaleDateString('en-CA', { timeZone: TZ });

/** "Fri, 26 Dec" for a YYYY-MM-DD value (read at noon UTC so the day never slips). */
export const prettyDate = (iso: string) =>
  new Date(`${iso}T12:00:00Z`).toLocaleDateString('en-GB', { weekday: 'short', day: 'numeric', month: 'short', timeZone: 'UTC' });

export type DatePreset = { label: string; value: string };

/**
 * A date field that works the same on iOS, Android and desktop.
 *
 * iOS Safari draws an empty <input type="date"> as a blank box with no hint, ignores min/max,
 * and widens it past its container. Here the native input is laid transparently over a plain
 * button-like face, so a tap still opens the system date picker, while the face always shows
 * the chosen date or a placeholder. Optional presets give one-tap answers ("In a week").
 */
export function DateField({ value, onChange, min, max, placeholder = 'Pick a date', presets, clearable, label }: {
  value: string; onChange: (v: string) => void; min?: string; max?: string; placeholder?: string;
  presets?: DatePreset[]; clearable?: boolean; label?: string;
}) {
  const set = (v: string) => {
    // iOS ignores min/max on the wheel, so hold the line here.
    if (v && min && v < min) v = min;
    if (v && max && v > max) v = max;
    onChange(v);
  };
  return (
    <div className="date-field">
      <div className={`input date-face${value ? '' : ' placeholder'}`}>
        <CalendarDays size={18} aria-hidden />
        <span className="date-val">{value ? prettyDate(value) : placeholder}</span>
        <input type="date" className="date-native" value={value} min={min} max={max} aria-label={label ?? placeholder}
          onChange={(e) => set(e.target.value)}
          onClick={(e) => { try { (e.currentTarget as HTMLInputElement & { showPicker?: () => void }).showPicker?.(); } catch { /* not allowed here; the native tap still works */ } }} />
        {clearable && value && (
          <button type="button" className="date-clear" aria-label="Clear date" onClick={() => onChange('')}><X size={16} /></button>
        )}
      </div>
      {presets && presets.length > 0 && (
        <div className="date-presets">
          {presets.map((p) => (
            <button key={p.label} type="button" className={`chip${value === p.value ? ' on' : ''}`} aria-pressed={value === p.value} onClick={() => set(p.value)}>{p.label}</button>
          ))}
        </div>
      )}
    </div>
  );
}
