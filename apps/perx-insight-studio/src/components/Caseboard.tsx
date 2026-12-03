import {
  ArrowUpRight,
  CalendarClock,
  FileText,
  FileSearch,
  Mail,
} from "lucide-react";
import { demoClaim, type MarketingCopy } from "@/i18n/marketing";

type CaseboardProps = {
  copy: MarketingCopy;
};

export function Caseboard({ copy }: CaseboardProps) {
  const [assignment, email, call, field, estimate] = copy.home.boardEvents;
  const month = copy.language === "IT" ? "dic" : "Dec";

  return (
    <div className="caseboard relative overflow-hidden rounded-[1.25rem] border border-white/10 bg-[#102537] p-3 shadow-[0_32px_80px_-36px_rgba(2,12,22,0.9)] sm:p-4">
      <div className="absolute inset-x-0 top-0 h-28 bg-[radial-gradient(ellipse_at_top,rgba(123,216,192,0.16),transparent_72%)]" aria-hidden />
      <div className="relative overflow-hidden rounded-[0.9rem] border border-white/10 bg-[#0a1a29]">
        <div className="flex items-center justify-between border-b border-white/10 px-4 py-3 text-[10px] font-semibold tracking-[0.16em] text-white/55 uppercase">
          <span>PerX / {copy.home.boardLabel}</span>
          <span className="rounded-full bg-[#7bd8c0]/15 px-2 py-1 text-[#a8f1dc]">{copy.home.boardStatus}</span>
        </div>

        <div className="grid gap-0 lg:grid-cols-[1.18fr_.82fr]">
          <div className="border-b border-white/10 p-4 sm:p-5 lg:border-r lg:border-b-0">
            <div className="flex items-start justify-between gap-4">
              <div>
                <p className="font-mono text-xs text-[#a8f1dc]">{demoClaim.reference}</p>
                <h2 className="mt-2 font-display text-xl font-semibold tracking-[-0.035em] text-white sm:text-2xl">{copy.home.boardTitle}</h2>
                <p className="mt-1 text-sm text-white/55">{demoClaim.person} · {demoClaim.policy}</p>
              </div>
              <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full border border-white/10 bg-white/5 text-[#f5a64a]"><ArrowUpRight className="h-4 w-4" aria-hidden /></div>
            </div>

            <div className="mt-6 space-y-0 border-l border-white/10 pl-4">
              {[[FileText, assignment, `10 ${month}`], [Mail, email, `10 ${month}`], [FileSearch, call, `11 ${month}`], [CalendarClock, field, `11 ${month}`]].map(([Icon, label, date], index) => {
                const EventIcon = Icon as typeof FileText;
                return (
                  <div key={String(label)} className="relative flex items-center gap-3 py-2.5 text-sm">
                    <span className="absolute -left-[1.32rem] flex h-3 w-3 items-center justify-center rounded-full bg-[#7bd8c0] ring-4 ring-[#0a1a29]" aria-hidden />
                    <EventIcon className="h-3.5 w-3.5 text-white/45" aria-hidden />
                    <span className={index === 3 ? "font-medium text-white" : "text-white/70"}>{label as string}</span>
                    <span className="ml-auto font-mono text-[11px] text-white/35">{date as string}</span>
                  </div>
                );
              })}
            </div>
          </div>

          <div className="p-4 sm:p-5">
            <p className="text-[10px] font-semibold tracking-[0.16em] text-white/45 uppercase">{copy.home.boardNextLabel}</p>
            <p className="mt-3 font-display text-base font-medium leading-snug text-white">{copy.home.boardNext}</p>
            <div className="mt-6 rounded-xl border border-white/10 bg-white/[0.045] p-3.5">
              <div className="flex items-center justify-between gap-3 text-xs text-white/60"><span>{estimate}</span><span className="h-2 w-2 rounded-full bg-[#f5a64a]" aria-hidden="true" /></div>
            </div>
            <p className="mt-4 text-xs leading-relaxed text-white/42">{copy.home.disclaimer}</p>
          </div>
        </div>
      </div>
    </div>
  );
}
