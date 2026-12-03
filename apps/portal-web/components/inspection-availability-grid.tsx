"use client";

export type InspectionDay = {
  date: string;
  is_available: boolean;
  slot_count: number;
  slots: { id: string; date: string; label: string; available_cat_count: number }[];
};

export function InspectionAvailabilityGrid({ days, selectedKeys, onToggle, formatDay, disabled = false, locale = "it", showCatCount = true }: {
  days: InspectionDay[];
  selectedKeys: string[];
  onToggle: (key: string) => void;
  formatDay: (date: string) => string;
  disabled?: boolean;
  locale?: "it" | "en";
  showCatCount?: boolean;
}) {
  return (
    <div className="inspection-days-grid">
      {days.map((day) => (
        <article key={day.date} className={`inspection-day-card${!day.is_available ? " inspection-day-card--disabled" : ""}`}>
          <div className="inspection-day-card__header">
            <strong>{formatDay(day.date)}</strong>
            <span>{day.is_available ? locale === "it" ? `${day.slot_count} fasce disponibili` : `${day.slot_count} available slots` : locale === "it" ? "Nessuna disponibilità" : "No availability"}</span>
          </div>
          {day.slots.length ? (
            <div className="inspection-slot-grid">
              {day.slots.map((slot) => {
                const key = `${slot.date}::${slot.label}`;
                const selected = selectedKeys.includes(key);
                return (
                  <button key={slot.id} type="button" className={`inspection-slot-button${selected ? " inspection-slot-button--selected" : ""}`} disabled={disabled} aria-pressed={selected} onClick={() => onToggle(key)}>
                    <strong>{slot.label}</strong>
                    {showCatCount && <span>{slot.available_cat_count} {locale === "it" ? "CAT compatibili" : "available CAT partners"}</span>}
                  </button>
                );
              })}
            </div>
          ) : <p className="support-copy">{locale === "it" ? "Questa giornata resta non disponibile per tutti i CAT della zona." : "No local CAT partners are available on this day."}</p>}
        </article>
      ))}
    </div>
  );
}
