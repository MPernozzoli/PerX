import Link from "next/link";
import { ArrowDownRight, ArrowRight, Check, FileSearch, FolderOpen, MessageSquare, ShieldCheck, Sparkles } from "lucide-react";
import { Caseboard } from "@/components/Caseboard";
import { ContactSection } from "@/components/ContactSection";
import { Footer } from "@/components/Footer";
import { SiteHeader } from "@/components/SiteHeader";
import { getMarketingCopy, localePath, type Locale } from "@/i18n/marketing";

const homeContent = {
  it: {
    eyebrow: "LA PIATTAFORMA OPERATIVA PER IL LAVORO PERITALE",
    title: "Un sinistro. Tutto quello che serve per gestirlo.",
    intro: "PerX collega pratiche, persone e comunicazioni. L’intelligenza artificiale aiuta a preparare il lavoro, il perito mantiene il controllo.",
    explore: "Segui un sinistro",
    contact: "Parliamo del tuo studio",
    heroNote: "Un percorso interattivo, dalla prima notifica alla chiusura.",
    line: "UNA PRATICA. UN CONTESTO CONDIVISO.",
    lineItems: ["Studio", "Assicurato", "Tecnici", "Compagnia"],
    statementLabel: "IL PROBLEMA CHE AFFRONTIAMO",
    statement: "Una pratica non dovrebbe perdersi tra una casella email, una telefonata e un foglio di calcolo.",
    statementBody: "Ogni sinistro coinvolge persone diverse, documenti, decisioni e scadenze. PerX porta questi elementi nello stesso flusso, così il lavoro resta leggibile anche quando cambia chi se ne occupa.",
    featureLabel: "DENTRO PERX",
    featureTitle: "Tutto ciò che serve, collegato alla pratica.",
    features: [
      ["Un dossier che tiene il filo", "Documenti, attività, eventi e dati della perizia sono organizzati attorno al sinistro."],
      ["Comunicazioni nel contesto", "Email e chiamate aiutano lo studio a ritrovare conversazioni e informazioni legate alla pratica."],
      ["Dal portale al territorio", "L’assicurato condivide informazioni e disponibilità; lo studio coordina il lavoro dei tecnici."],
    ],
    aiLabel: "PERSONE + INTELLIGENZA ARTIFICIALE",
    aiTitle: "L’IA prepara. Il perito decide.",
    aiBody: "Documenti da leggere, informazioni da verificare, una stima da costruire: PerX affianca il professionista nella preparazione della pratica e rende più semplice ritrovare il ragionamento dietro alle decisioni.",
    aiPoints: ["Informazioni e documenti nel contesto", "Controlli e questioni da esaminare", "Decisioni e supervisione al perito"],
    aiCardLabel: "IL LAVORO DEL PERITO",
    aiCardTitle: "Più spazio alle decisioni che contano.",
    aiCardBody: "Una pratica chiara aiuta a capire cosa è stato fatto, cosa manca e dove serve attenzione.",
    journeyLabel: "PROVALO IN PRIMA PERSONA",
    journeyTitle: "Segui un sinistro, passo dopo passo.",
    journeyBody: "Un danno da fenomeno elettrico, una pompa sommersa, una pratica da portare avanti. Scegli l’appuntamento e scopri come si collegano sopralluogo, perizia, comunicazioni e atto.",
    journeyCta: "Inizia il percorso interattivo",
    journeyNote: "Scenario illustrativo con dati di esempio. Alcuni passaggi mostrano il flusso previsto.",
  },
  en: {
    eyebrow: "THE OPERATING PLATFORM FOR CLAIMS PROFESSIONALS",
    title: "One claim. Everything it takes to handle it.",
    intro: "PerX connects claims, people and communications. AI helps prepare the work while the adjuster stays in control.",
    explore: "Follow a claim",
    contact: "Talk about your firm",
    heroNote: "An interactive journey, from first notification to closure.",
    line: "ONE CLAIM. SHARED CONTEXT.",
    lineItems: ["The firm", "Policyholder", "Technicians", "Insurer"],
    statementLabel: "THE PROBLEM WE ADDRESS",
    statement: "A claim should not get lost between an inbox, a phone call and a spreadsheet.",
    statementBody: "Every claim involves different people, documents, decisions and deadlines. PerX brings them into one workflow, so the work remains clear even as it changes hands.",
    featureLabel: "INSIDE PERX",
    featureTitle: "Everything the claim needs, connected.",
    features: [
      ["A dossier that holds the thread", "Documents, tasks, events and assessment data are organised around the claim."],
      ["Communications in context", "Emails and calls help the firm find conversations and information related to the claim."],
      ["From portal to field", "The policyholder shares information and availability; the firm coordinates the technicians’ work."],
    ],
    aiLabel: "PEOPLE + ARTIFICIAL INTELLIGENCE",
    aiTitle: "AI prepares. The adjuster decides.",
    aiBody: "Documents to read, information to check, an estimate to build: PerX supports professionals as they prepare a claim and helps them find the reasoning behind decisions.",
    aiPoints: ["Information and documents in context", "Checks and questions to review", "Decisions and oversight with the adjuster"],
    aiCardLabel: "THE ADJUSTER’S WORK",
    aiCardTitle: "More room for the decisions that matter.",
    aiCardBody: "A clear claim helps everyone see what has been done, what remains and where attention is needed.",
    journeyLabel: "TRY IT FOR YOURSELF",
    journeyTitle: "Follow one claim, step by step.",
    journeyBody: "An electrical incident, a submersible pump, a claim to move forward. Choose the appointment and see how inspection, assessment, communications and agreement connect.",
    journeyCta: "Start the interactive journey",
    journeyNote: "Illustrative scenario with example data. Some steps show the intended workflow.",
  },
} as const;

const icons = [FolderOpen, MessageSquare, FileSearch];

export default function Index({ locale }: { locale: Locale }) {
  const copy = getMarketingCopy(locale);
  const t = homeContent[locale];
  const journey = localePath(locale, "journey");

  return (
    <div className="min-h-screen bg-perx-paper text-perx-ink">
      <section className="relative overflow-hidden bg-[#0a1a29] text-white">
        <div className="hero-grid absolute inset-0 opacity-70" aria-hidden="true" />
        <div className="absolute inset-0 bg-[radial-gradient(circle_at_78%_20%,rgba(123,216,192,0.14),transparent_22rem),radial-gradient(circle_at_8%_80%,rgba(245,166,74,0.15),transparent_26rem)]" aria-hidden="true" />
        <SiteHeader locale={locale} page="home" tone="ink" />
        <div className="relative mx-auto grid max-w-7xl items-center gap-12 px-6 pb-16 pt-12 md:px-10 md:pb-24 md:pt-20 lg:min-h-[calc(100svh-5.5rem)] lg:grid-cols-[.94fr_1.06fr] lg:gap-16">
          <div className="max-w-2xl">
            <p className="font-display text-xs font-semibold tracking-[0.19em] text-[#a8f1dc]">{t.eyebrow}</p>
            <h1 className="mt-5 font-display text-[clamp(2.85rem,5.7vw,6rem)] font-semibold leading-[.98] tracking-[-0.06em] text-white">{t.title}</h1>
            <p className="mt-6 max-w-xl text-base leading-relaxed text-white/70 md:text-lg">{t.intro}</p>
            <div className="mt-9 flex flex-wrap items-center gap-3"><Link href={journey} className="inline-flex min-h-12 items-center gap-2 rounded-full bg-[#f5a64a] px-5 py-3 text-sm font-semibold text-[#102537] transition hover:bg-[#ffd083]">{t.explore}<ArrowRight className="h-4 w-4" aria-hidden="true" /></Link><a href="#contatto" className="inline-flex min-h-12 items-center gap-2 rounded-full border border-white/25 px-5 py-3 text-sm font-semibold text-white transition hover:border-white/50 hover:bg-white/5">{t.contact}<ArrowDownRight className="h-4 w-4" aria-hidden="true" /></a></div>
            <p className="mt-5 text-xs leading-relaxed text-white/50">{t.heroNote}</p>
          </div>
          <Link href={journey} className="home-case-link block rounded-[1.25rem]" aria-label={t.journeyCta}><Caseboard copy={copy} /><span className="mt-3 flex items-center justify-end gap-2 text-xs font-semibold text-[#a8f1dc]">{t.explore} <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" /></span></Link>
        </div>
      </section>

      <section className="home-connection" aria-label={t.line}><div className="home-connection-inner"><p>{t.line}</p><div>{t.lineItems.map((item, index) => <span key={item}><i aria-hidden="true" />{item}{index < t.lineItems.length - 1 && <span className="home-connection-rule" aria-hidden="true" />}</span>)}</div></div></section>

      <main>
        <section className="mx-auto grid max-w-7xl gap-10 px-6 py-20 md:px-10 md:py-28 lg:grid-cols-[1.1fr_.65fr] lg:gap-20">
          <div><p className="home-label">{t.statementLabel}</p><h2 className="mt-5 max-w-4xl font-display text-3xl font-semibold leading-[1.1] tracking-[-.045em] md:text-5xl">{t.statement}</h2></div>
          <p className="max-w-lg self-end text-base leading-relaxed text-perx-steel md:text-lg">{t.statementBody}</p>
        </section>

        <section className="border-y border-[#d6e0e1] bg-[#eaf0ef]"><div className="mx-auto max-w-7xl px-6 py-20 md:px-10 md:py-24"><div className="max-w-3xl"><p className="home-label">{t.featureLabel}</p><h2 className="mt-4 font-display text-3xl font-semibold tracking-[-.04em] md:text-5xl">{t.featureTitle}</h2></div><div className="home-features">{t.features.map(([title, description], index) => { const Icon = icons[index]; return <article key={title}><span className="home-feature-icon"><Icon size={20} aria-hidden="true" /></span><h3>{title}</h3><p>{description}</p></article>; })}</div></div></section>

        <section className="mx-auto grid max-w-7xl gap-12 px-6 py-20 md:px-10 md:py-28 lg:grid-cols-[1fr_.8fr] lg:items-center lg:gap-24"><div><p className="home-label">{t.aiLabel}</p><h2 className="mt-4 max-w-xl font-display text-3xl font-semibold tracking-[-.04em] md:text-5xl">{t.aiTitle}</h2><p className="mt-6 max-w-xl text-base leading-relaxed text-perx-steel md:text-lg">{t.aiBody}</p><ul className="mt-8 space-y-3">{t.aiPoints.map((point) => <li key={point} className="flex items-center gap-3 text-sm font-medium text-[#2c4d48]"><Check size={16} className="text-[#16826d]" aria-hidden="true" />{point}</li>)}</ul></div><div className="home-ai-card"><div className="home-ai-card-top"><span><Sparkles size={16} aria-hidden="true" /> PERX</span><ShieldCheck size={19} aria-hidden="true" /></div><div className="home-ai-card-body"><p>{t.aiCardLabel}</p><h3>{t.aiCardTitle}</h3><span>{t.aiCardBody}</span></div><div className="home-ai-card-line" aria-hidden="true"><i /><i /><i /><i /></div></div></section>

        <section className="home-journey"><div className="home-journey-inner"><div><p>{t.journeyLabel}</p><h2>{t.journeyTitle}</h2></div><div><p>{t.journeyBody}</p><Link href={journey}>{t.journeyCta}<ArrowRight size={17} aria-hidden="true" /></Link><small>{t.journeyNote}</small></div></div></section>
      </main>
      <ContactSection locale={locale} />
      <Footer locale={locale} />
    </div>
  );
}
