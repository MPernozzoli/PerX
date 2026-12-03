import { Footer } from "@/components/Footer";
import { SiteHeader } from "@/components/SiteHeader";
import { legal, type LegalPageId } from "@/content/legal";
import type { Locale } from "@/i18n/marketing";

const Legal = ({ locale, page }: { locale: Locale; page: LegalPageId }) => {
  const doc = legal[locale][page];
  return (
    <div className="min-h-screen bg-[#f3f6f7] text-perx-ink">
      <div className="border-b border-perx-line bg-perx-paper/85"><SiteHeader locale={locale} page={page} /></div>
      <main className="mx-auto max-w-3xl px-6 py-14 md:py-20">
        <h1 className="font-display text-4xl font-semibold tracking-[-.04em] md:text-5xl">{doc.title}</h1>
        <p className="mt-3 text-sm text-perx-steel">{doc.updated}</p>
        <p className="mt-8 leading-relaxed">{doc.intro}</p>
        {doc.sections.map((section) => (
          <section key={section.title} className="mt-10">
            <h2 className="font-display text-xl font-semibold tracking-tight">{section.title}</h2>
            {section.paragraphs?.map((text) => <p key={text} className="mt-3 leading-relaxed text-perx-steel">{text}</p>)}
            {section.items && <ul className="mt-3 list-disc space-y-2 pl-5 leading-relaxed text-perx-steel">{section.items.map((text) => <li key={text}>{text}</li>)}</ul>}
          </section>
        ))}
      </main>
      <Footer locale={locale} />
    </div>
  );
};

export default Legal;
