import Link from "next/link";
import { ArrowRight } from "lucide-react";
import { ContactSection } from "@/components/ContactSection";
import { Footer } from "@/components/Footer";
import { JourneyBoard } from "@/components/JourneyBoard";
import { SiteHeader } from "@/components/SiteHeader";
import { getMarketingCopy, type Locale } from "@/i18n/marketing";

const ComeFunziona = ({ locale }: { locale: Locale }) => {
  const copy = getMarketingCopy(locale);
  return (
    <div className="min-h-screen overflow-x-hidden bg-[#f3f6f7] text-perx-ink">
      <div className="border-b border-perx-line bg-perx-paper/85 backdrop-blur-sm"><SiteHeader locale={locale} page="journey" /></div>
      <main>
        <header className="mx-auto max-w-7xl px-6 pb-4 pt-14 md:px-10 md:pb-7 md:pt-20">
          <p className="font-display text-xs font-semibold tracking-[0.18em] text-perx-coral uppercase">{copy.journey.eyebrow}</p>
          <div className="mt-4 grid gap-8 lg:grid-cols-[1.15fr_.85fr] lg:items-end"><h1 className="max-w-4xl font-display text-[clamp(3rem,6vw,5.7rem)] font-semibold leading-[.95] tracking-[-.06em]">{copy.journey.title}</h1><p className="max-w-xl text-base leading-relaxed text-perx-steel md:text-lg">{copy.journey.intro}</p></div>
        </header>
        <JourneyBoard copy={copy} />
        <section className="mx-auto max-w-7xl px-6 py-20 md:px-10 md:py-28"><div className="border-l-2 border-[#f5a64a] pl-6 md:grid md:grid-cols-[1fr_auto] md:items-end md:gap-10"><p className="max-w-3xl font-display text-2xl font-medium leading-snug tracking-tight text-perx-ink md:text-3xl">{copy.journey.summary}</p><Link href="#contatto" className="mt-6 inline-flex items-center gap-2 font-display text-sm font-semibold text-[#12765b] transition hover:text-perx-ink md:mt-0">{copy.journey.closeCta}<ArrowRight className="h-4 w-4" /></Link></div></section>
      </main>
      <ContactSection locale={locale} />
      <Footer locale={locale} />
    </div>
  );
};

export default ComeFunziona;
