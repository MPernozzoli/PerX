import { ExternalLink } from "lucide-react";
import Link from "next/link";
import { getMarketingCopy, localePath, type Locale } from "@/i18n/marketing";

export const Footer = ({ locale }: { locale: Locale }) => {
  const copy = getMarketingCopy(locale);
  return (
    <footer className="border-t border-white/10 bg-[var(--ink)] py-10 text-white">
      <div className="mx-auto flex max-w-7xl flex-col gap-6 px-6 md:px-10">
        <div className="flex flex-col items-start justify-between gap-4 md:flex-row md:items-center"><p className="text-sm text-white/50">© {new Date().getFullYear()} PerX.it — {copy.footer.tagline}</p><div className="flex flex-wrap gap-6 text-sm"><Link href={localePath(locale, "journey")} className="text-white/50 transition hover:text-white">{copy.footer.journey}</Link><Link href={localePath(locale, "privacy")} className="text-white/50 transition hover:text-white">{copy.footer.privacy}</Link><Link href={localePath(locale, "cookies")} className="text-white/50 transition hover:text-white">{copy.footer.cookies}</Link></div></div>
        <div className="border-t border-white/10 pt-6"><p className="text-xs text-white/40">{copy.footer.madeBy}{" "}<a href="https://pynkstudio.eu" target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 font-medium text-white/70 hover:text-white">PynkStudio <ExternalLink className="h-3 w-3" /></a></p></div>
      </div>
    </footer>
  );
};
