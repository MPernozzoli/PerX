import type { Locale } from "@/i18n/marketing";

export const controller = {
  name: "PYNK STUDIO di Pernozzoli Massimo",
  address: "Via Gino Severini 1, Milano (MI)",
  vat: "13577530960",
  email: "info@perx.it",
  pec: "massimo.pernozzoli@widipec.it",
};

export type LegalPageId = "privacy" | "cookies";
export type LegalSection = { title: string; paragraphs?: string[]; items?: string[] };
export type LegalDocument = { title: string; updated: string; intro: string; sections: LegalSection[] };

const who = `${controller.name}, ${controller.address}, P.IVA ${controller.vat}`;
const whoEn = `${controller.name}, ${controller.address}, VAT no. ${controller.vat}`;

export const legal: Record<Locale, Record<LegalPageId, LegalDocument>> = {
  it: {
    privacy: {
      title: "Informativa privacy",
      updated: "Ultimo aggiornamento: 3 dicembre 2026",
      intro: "Questa informativa, resa ai sensi dell’art. 13 del Regolamento (UE) 2016/679 (GDPR), riguarda il sito vetrina perx.it e i suoi domini alias. Non riguarda i trattamenti svolti nell’uso della piattaforma PerX, delle app e del portale assicurati, che seguono informative e accordi separati.",
      sections: [
        { title: "Titolare del trattamento", paragraphs: [`Il titolare è ${who}. Per qualsiasi richiesta sulla privacy: ${controller.email}. PEC: ${controller.pec}.`] },
        { title: "Quali dati trattiamo", items: [
          "Modulo di contatto: nome, email, studio o azienda (facoltativo) e contenuto del messaggio. Ti invitiamo a non inserire dati di sinistri, di assicurati o categorie particolari di dati.",
          "Aggiornamenti su PerX: se spunti la casella facoltativa, nome, email, studio e data di iscrizione.",
          "Dati tecnici: indirizzo IP, data e ora, pagina richiesta, browser e sistema operativo, registrati dai sistemi che erogano il sito. La lingua preferita del browser viene letta per mostrarti la versione italiana o inglese.",
          "Email inviate in seguito alla richiesta: destinatario, contenuto, esito dell’invio, errori, rimbalzi e segnalazioni.",
        ] },
        { title: "Perché li trattiamo e su quale base", items: [
          "Rispondere alla tua richiesta e inviarti la conferma di ricezione: misure precontrattuali su tua richiesta (art. 6, par. 1, lett. b).",
          "Inviarti aggiornamenti su PerX: consenso (art. 6, par. 1, lett. a), revocabile in ogni momento senza pregiudicare i trattamenti precedenti.",
          "Garantire funzionamento e sicurezza del sito, prevenire abusi e non scrivere più a chi ha chiesto di non ricevere email: legittimo interesse (art. 6, par. 1, lett. f).",
          "Adempiere a obblighi di legge e rispondere a richieste delle autorità: obbligo legale (art. 6, par. 1, lett. c).",
        ] },
        { title: "Conferimento dei dati", paragraphs: ["Nome, email e messaggio sono necessari per risponderti: senza non possiamo gestire la richiesta. Studio e iscrizione agli aggiornamenti sono facoltativi."] },
        { title: "Chi può ricevere i dati", paragraphs: ["I dati sono accessibili alle persone autorizzate dal titolare e ai fornitori che operano come responsabili del trattamento o titolari autonomi:"], items: [
          "Vercel Inc.: hosting ed erogazione del sito.",
          "Supabase: database del gestionale contatti (CRM) di PynkStudio, dove sono registrate richieste e scelte sugli aggiornamenti.",
          "Resend: invio delle email di conferma e degli avvisi interni.",
          "Register.it e Amazon Web Services: servizi di posta del dominio perx.it.",
          "Consulenti e autorità, quando necessario o richiesto dalla legge.",
        ] },
        { title: "Trasferimenti fuori dallo Spazio economico europeo", paragraphs: ["Alcuni fornitori possono trattare dati fuori dallo Spazio economico europeo, in particolare negli Stati Uniti. In questi casi il trasferimento si basa su una decisione di adeguatezza, incluso l’EU-U.S. Data Privacy Framework per le organizzazioni aderenti, o sulle clausole contrattuali standard della Commissione europea. Puoi chiederci maggiori informazioni."] },
        { title: "Per quanto tempo", items: [
          "Richieste di contatto: fino a 24 mesi dall’ultimo scambio, salvo che nasca un rapporto contrattuale.",
          "Aggiornamenti su PerX: fino alla revoca del consenso.",
          "Registri di invio delle email: fino a 12 mesi.",
          "Elenco delle revoche e degli indirizzi bloccati: per il tempo necessario a rispettare la scelta.",
          "Log tecnici: per i tempi brevi previsti dai fornitori, salvo necessità di accertare illeciti.",
        ] },
        { title: "I tuoi diritti", paragraphs: [`Puoi chiedere accesso, rettifica, cancellazione, limitazione e portabilità dei dati, opporti ai trattamenti basati sul legittimo interesse e revocare il consenso, scrivendo a ${controller.email}. Puoi inoltre proporre reclamo al Garante per la protezione dei dati personali (garanteprivacy.it) o all’autorità del tuo Stato.`] },
        { title: "Decisioni automatizzate e dimostrazione", paragraphs: ["Il sito non svolge profilazione né decisioni automatizzate. La pratica mostrata nella dimostrazione usa persone e dati inventati: le interazioni nella demo non inviano comunicazioni reali."] },
      ],
    },
    cookies: {
      title: "Cookie policy",
      updated: "Ultimo aggiornamento: 3 dicembre 2026",
      intro: "I cookie sono piccoli file che un sito può salvare sul dispositivo. Strumenti simili, come la memoria locale del browser, seguono le stesse regole.",
      sections: [
        { title: "Cosa usa perx.it", paragraphs: ["Il sito non usa cookie di profilazione, di marketing o di analisi statistica, né pixel di tracciamento. Per questo non mostra un banner di consenso."] },
        { title: "Strumenti tecnici", paragraphs: ["La lingua è indicata nell’indirizzo della pagina e, al primo accesso, è dedotta dalle preferenze del browser senza salvare cookie. Il modulo di contatto non salva cookie né dati nella memoria locale del browser; il sito non prevede accessi con account."] },
        { title: "Link esterni", paragraphs: ["Seguendo un link verso un altro sito si applicano le regole di quel sito."] },
        { title: "Come gestirli", paragraphs: ["Puoi cancellare o bloccare cookie e memoria locale dalle impostazioni del browser."] },
        { title: "Titolare e modifiche", paragraphs: [`Titolare: ${who}. Contatto: ${controller.email}. Se introdurremo strumenti non tecnici, aggiorneremo questa pagina e chiederemo il consenso prima di attivarli.`] },
      ],
    },
  },
  en: {
    privacy: {
      title: "Privacy notice",
      updated: "Last updated: 3 December 2026",
      intro: "This notice, provided under Article 13 of Regulation (EU) 2016/679 (GDPR), covers the perx.it marketing website and its alias domains. It does not cover processing within the PerX platform, apps and policyholder portal, which are governed by separate notices and agreements.",
      sections: [
        { title: "Data controller", paragraphs: [`The controller is ${whoEn}. For any privacy request: ${controller.email}. Certified email (PEC): ${controller.pec}.`] },
        { title: "Data we process", items: [
          "Contact form: name, email, firm or company (optional) and your message. Please do not include claim data, policyholder data or special categories of data.",
          "PerX updates: if you tick the optional box, name, email, firm and subscription date.",
          "Technical data: IP address, date and time, requested page, browser and operating system, recorded by the systems serving the site. Your browser language is read to show the Italian or English version.",
          "Emails sent following your enquiry: recipient, content, delivery outcome, errors, bounces and complaints.",
        ] },
        { title: "Purposes and legal bases", items: [
          "Replying to your enquiry and confirming receipt: pre-contractual steps at your request (Art. 6(1)(b)).",
          "Sending PerX updates: consent (Art. 6(1)(a)), which you may withdraw at any time without affecting earlier processing.",
          "Running and securing the site, preventing abuse and not contacting people who asked not to receive email: legitimate interests (Art. 6(1)(f)).",
          "Complying with the law and authority requests: legal obligation (Art. 6(1)(c)).",
        ] },
        { title: "Whether you must provide data", paragraphs: ["Name, email and message are needed to reply: without them we cannot handle your enquiry. Firm name and updates are optional."] },
        { title: "Recipients", paragraphs: ["Data is accessible to people authorised by the controller and to providers acting as processors or independent controllers:"], items: [
          "Vercel Inc.: website hosting and delivery.",
          "Supabase: database of PynkStudio’s contact management system (CRM), where enquiries and update choices are recorded.",
          "Resend: sending confirmation emails and internal notifications.",
          "Register.it and Amazon Web Services: mail services for the perx.it domain.",
          "Advisers and authorities, where necessary or required by law.",
        ] },
        { title: "Transfers outside the European Economic Area", paragraphs: ["Some providers may process data outside the European Economic Area, particularly in the United States. Such transfers rely on an adequacy decision, including the EU-U.S. Data Privacy Framework for participating organisations, or on the European Commission’s standard contractual clauses. You may ask us for more information."] },
        { title: "Retention", items: [
          "Enquiries: up to 24 months from the last exchange, unless a contractual relationship follows.",
          "PerX updates: until you withdraw consent.",
          "Email delivery records: up to 12 months.",
          "Withdrawal and blocked-address lists: as long as needed to honour your choice.",
          "Technical logs: for the short periods set by providers, unless needed to investigate unlawful activity.",
        ] },
        { title: "Your rights", paragraphs: [`You may request access, rectification, erasure, restriction and portability, object to processing based on legitimate interests and withdraw consent, by writing to ${controller.email}. You may also lodge a complaint with the Italian Data Protection Authority (garanteprivacy.it) or your national authority.`] },
        { title: "Automated decisions and demonstration", paragraphs: ["The site performs no profiling or automated decision-making. The claim shown in the demo uses invented people and data: demo interactions send no real communications."] },
      ],
    },
    cookies: {
      title: "Cookie policy",
      updated: "Last updated: 3 December 2026",
      intro: "Cookies are small files a website may store on your device. Similar tools, such as browser local storage, follow the same rules.",
      sections: [
        { title: "What perx.it uses", paragraphs: ["The site uses no profiling, marketing or analytics cookies and no tracking pixels. It therefore shows no consent banner."] },
        { title: "Technical tools", paragraphs: ["The language is part of the page address and, on first visit, is inferred from browser preferences without storing cookies. The contact form stores no cookies or browser local storage data; the site offers no account sign-in."] },
        { title: "External links", paragraphs: ["If you follow a link to another website, that website’s rules apply."] },
        { title: "Managing storage", paragraphs: ["You can delete or block cookies and local storage in your browser settings."] },
        { title: "Controller and changes", paragraphs: [`Controller: ${whoEn}. Contact: ${controller.email}. If we introduce non-technical tools, we will update this page and ask for consent before enabling them.`] },
      ],
    },
  },
};
