import Link from "next/link";
import perxLogo from "@/assets/perx-logo.png";
import { getMarketingCopy, localePath, type Locale } from "@/i18n/marketing";

type SiteHeaderProps = {
  locale: Locale;
  page: "home" | "journey" | "unsubscribe" | "privacy" | "cookies";
  tone?: "ink" | "paper";
};

export const SiteHeader = ({ locale, page, tone = "paper" }: SiteHeaderProps) => {
  const copy = getMarketingCopy(locale);
  const onInk = tone === "ink";
  const otherLocale = locale === "it" ? "en" : "it";
  const localeTarget = localePath(otherLocale, page === "unsubscribe" ? "home" : page);
  const journeyPath = localePath(locale, "journey");
  const homePath = localePath(locale, "home");

  return (
    <header className={`relative z-20 mx-auto flex max-w-7xl items-center justify-between px-6 py-5 md:px-10 ${onInk ? "text-white" : "text-[var(--ink)]"}`}>
      <Link href={homePath} className="flex items-center gap-3" aria-label={locale === "it" ? "Home PerX" : "PerX home"}>
        <img src={perxLogo.src} alt="" className="h-9 w-9 rounded-[0.65rem] object-contain" />
        <span className="font-display text-lg font-semibold tracking-tight">PerX</span>
      </Link>
      <nav aria-label={copy.nav.menu} className="flex items-center gap-3 text-sm font-medium sm:gap-5 md:gap-7">
        <Link href={journeyPath} className={`hidden transition sm:inline ${page === "journey" ? (onInk ? "text-white" : "text-perx-ink") : (onInk ? "text-white/65 hover:text-white" : "text-perx-steel hover:text-perx-ink")}`}>{copy.nav.journey}</Link>
        <Link href={localeTarget} hrefLang={otherLocale} title={copy.nav.changeLanguage} className={`rounded-full border px-2.5 py-1.5 text-xs font-semibold tracking-wide transition ${onInk ? "border-white/20 text-white/80 hover:border-white/50 hover:text-white" : "border-[var(--mist)] text-perx-steel hover:border-perx-ink hover:text-perx-ink"}`}>{copy.alternateLanguage}</Link>
        <a href={page === "home" ? "#contatto" : `${homePath}#contatto`} className={onInk ? "rounded-full bg-white px-3.5 py-2 text-[var(--ink)] transition hover:bg-white/90" : "rounded-full bg-[var(--ink)] px-3.5 py-2 text-white transition hover:bg-[var(--ink)]/90"}>{copy.nav.contact}</a>
      </nav>
    </header>
  );
};
