export const locales = ["it", "en"] as const;

export type Locale = (typeof locales)[number];
export type MarketingPage = "home" | "journey" | "unsubscribe" | "privacy" | "cookies" | "not-found";

export const isLocale = (value: string): value is Locale =>
  locales.includes(value as Locale);

export const localePath = (locale: Locale, page: Exclude<MarketingPage, "not-found">) => {
  if (page === "home") return `/${locale}`;
  if (page === "journey") return locale === "it" ? "/it/come-funziona" : "/en/how-it-works";
  if (page === "privacy") return `/${locale}/privacy`;
  if (page === "cookies") return `/${locale}/cookie-policy`;
  return `/${locale}/unsubscribe`;
};

const sharedClaim = {
  reference: "26-123456",
  policy: "NA-CASA-441902",
  person: "Marco Bellini",
  city: "Milano",
  address: "Via dei Tigli 18",
  company: "NordAssicura S.p.A.",
  adjuster: "Elena Conti",
  cat: "Tecnici Milano",
};

export const marketing = {
  it: {
    language: "IT",
    languageLabel: "Italiano",
    alternateLanguage: "EN",
    alternateLanguageLabel: "English",
    nav: {
      journey: "Il percorso",
      contact: "Parliamone",
      menu: "Navigazione principale",
      changeLanguage: "Cambia lingua",
    },
    home: {
      eyebrow: "Sistema operativo per studi peritali",
      title: "Un sinistro. Tutto quello che serve per gestirlo.",
      intro:
        "PerX collega persone, documenti, comunicazioni e intelligenza artificiale lungo tutta la pratica. Dall’incarico alla stima, ogni passaggio ha il suo contesto.",
      primaryCta: "Segui una pratica",
      secondaryCta: "Parliamo del tuo studio",
      boardLabel: "Pratica in lavorazione · demo",
      boardTitle: "Fenomeno elettrico · Milano",
      boardStatus: "Sopralluogo da programmare",
      boardNextLabel: "Prossima azione",
      boardNext: "L’assicurato sceglie la fascia dal portale",
      boardEvents: [
        "Incarico ricevuto",
        "Email collegata",
        "Documenti analizzati",
        "Invito al portale",
        "Stima da predisporre",
      ],
      proof: "Una pratica, una fonte di verità.",
      systemsEyebrow: "Il lavoro non passa più di mano in mano",
      systemsTitle: "La pratica resta intera, anche quando lavora un intero ecosistema.",
      systemsIntro:
        "PerX collega il lavoro dello studio, dell’assicurato e della rete sul campo senza costringere nessuno a rincorrere aggiornamenti in strumenti separati.",
      systems: [
        ["Studio", "Priorità, responsabilità, documenti e calcoli nello stesso dossier."],
        ["Comunicazioni", "Email e chiamate diventano eventi leggibili della pratica, non tracce da ricostruire."],
        ["Territorio", "CAT, disponibilità e sopralluoghi entrano nel flusso quando servono."],
      ],
      journeyEyebrow: "Una pratica, in movimento",
      journeyTitle: "Dall’incarico alla stima, senza perdere il contesto.",
      journeyBody:
        "Una simulazione guidata mostra come la stessa pratica attraversa i momenti che oggi vivono in inbox, telefonate, fogli e software diversi.",
      journeyCta: "Apri il percorso completo",
      disclaimer: "Scenario dimostrativo con dati inventati. Nessun sinistro reale.",
    },
    journey: {
      eyebrow: "Il percorso di una pratica",
      title: "Un sinistro. Seguilo tu.",
      intro:
        "Una pompa sommersa si ferma dopo un fenomeno elettrico. Segui la pratica 26-123456, dall’appuntamento alla chiusura, e scopri come lavorano insieme persone e IA.",
      launch: "Inizia dall’incarico",
      backHome: "Torna alla home",
      demo: "Interfaccia dimostrativa · dati inventati",
      stages: [
        {
          id: "assignment",
          label: "Incarico",
          title: "Il dossier nasce già orientato.",
          actor: "Studio · PerX",
          copy: "Riferimento, polizza, priorità e responsabile sono nello stesso punto prima che la pratica inizi a frammentarsi.",
          surfaceTitle: "Nuovo incarico",
          detail: "Fenomeno elettrico · priorità standard",
        },
        {
          id: "email",
          label: "Email",
          title: "La posta diventa parte del contesto.",
          actor: "Studio · Comunicazioni",
          copy: "La mail della compagnia si aggancia alla pratica con allegati, mittente e richiesta: chi apre il dossier capisce subito perché conta.",
          surfaceTitle: "Messaggio collegato",
          detail: "Compagnia · documentazione incarico",
        },
        {
          id: "call",
          label: "Chiamata",
          title: "Una chiamata non sparisce dopo la telefonata.",
          actor: "Studio · Comunicazioni",
          copy: "Contatto, esito e prossimo passo restano nella storia del sinistro: niente promemoria personali da inseguire.",
          surfaceTitle: "Chiamata con assicurato",
          detail: "Esito · fascia di sopralluogo concordata",
        },
        {
          id: "field",
          label: "Sopralluogo",
          title: "Il territorio entra quando serve.",
          actor: "CAT · PerX Lite",
          copy: "Il CAT riceve una fermata chiara nella propria giornata. Lo studio vede assegnazione, finestra e stato senza chiedere aggiornamenti.",
          surfaceTitle: "Intervento confermato",
          detail: "Padova · 19 novembre · 10:00–12:00",
        },
        {
          id: "evidence",
          label: "Documenti",
          title: "Le evidenze restano accanto alla decisione.",
          actor: "Studio · Dossier",
          copy: "Foto, polizza e documenti entrano nel dossier ordinati per ciò che spiegano, non per dove sono arrivati.",
          surfaceTitle: "Documenti della pratica",
          detail: "7 elementi ordinati · 1 verifica aperta",
        },
        {
          id: "estimate",
          label: "Stima",
          title: "La stima chiude il cerchio, non apre un altro file.",
          actor: "Perito · Elaborato calcoli",
          copy: "Richiesto, accertato e liquidabile sono leggibili insieme a garanzia, franchigia ed evidenze che sostengono il ragionamento.",
          surfaceTitle: "Elaborato calcoli",
          detail: "Pronto per revisione del perito",
        },
      ],
      summary: "Una pratica, tante persone coinvolte. Tutte con il contesto giusto, quando serve.",
      next: "Prossima fase",
      previous: "Fase precedente",
      closeCta: "Vediamo come può funzionare nel tuo studio",
    },
    contact: {
      eyebrow: "Contatto",
      title: "Parliamo di come lavora il tuo studio.",
      intro:
        "Raccontaci volumi, compagnie e punti del processo che oggi richiedono più rincorse. Ti rispondiamo da info@perx.it.",
      name: "Nome",
      namePlaceholder: "Nome e cognome",
      email: "Email",
      emailPlaceholder: "nome@studio.it",
      company: "Studio",
      companyPlaceholder: "Nome dello studio",
      message: "Messaggio",
      messagePlaceholder: "Volumi, compagnie, cosa vorresti vedere…",
      newsletter: "Ricevi gli aggiornamenti su PerX (facoltativo)",
      submit: "Invia richiesta",
      submitting: "Invio in corso…",
      privacy: "Trattiamo i dati per rispondere alla richiesta e, solo se lo scegli, per inviarti aggiornamenti.",
      sentTitle: "Richiesta inviata",
      sentDescription: "Ti risponderemo a breve all’indirizzo email che hai indicato.",
      fieldsTitle: "Controlla i campi",
      fieldsDescription: "Alcuni dati non sono validi.",
      errorTitle: "Invio non riuscito",
      errorDescription: "Riprova più tardi oppure scrivi a info@perx.it.",
      validation: {
        name: "Inserisci il tuo nome.",
        email: "Inserisci un indirizzo email valido.",
        message: "Scrivi un breve messaggio.",
      },
    },
    footer: {
      tagline: "Sistema operativo per studi peritali.",
      journey: "Il percorso",
      privacy: "Privacy policy",
      cookies: "Cookie policy",
      madeBy: "Progettato e sviluppato da",
    },
    unsubscribe: {
      checking: "Stiamo verificando il link…",
      question: "Vuoi interrompere le email di PerX?",
      action: "Conferma annullamento",
      success: "La tua iscrizione è stata annullata. Non riceverai altre email da PerX.",
      already: "La tua iscrizione era già stata annullata.",
      invalid: "Il link non è valido oppure è scaduto.",
      error: "Non è stato possibile completare l’operazione. Riprova più tardi.",
      home: "Torna alla home",
    },
    notFound: {
      title: "Questa pagina non esiste.",
      body: "Forse il collegamento non è più disponibile, oppure è stato scritto in modo errato.",
      home: "Vai alla home",
    },
    metadata: {
      title: "PerX — Sistema operativo per studi peritali",
      description:
        "PerX collega sinistri, comunicazioni, documenti, CAT e stima in un unico flusso operativo per studi peritali.",
    },
  },
  en: {
    language: "EN",
    languageLabel: "English",
    alternateLanguage: "IT",
    alternateLanguageLabel: "Italiano",
    nav: {
      journey: "The journey",
      contact: "Let’s talk",
      menu: "Main navigation",
      changeLanguage: "Change language",
    },
    home: {
      eyebrow: "The operating system for adjusting firms",
      title: "One claim. Everything it takes to handle it.",
      intro:
        "PerX connects people, documents, communications and AI throughout the claim. From assignment to estimate, every step has the context it needs.",
      primaryCta: "Follow a claim",
      secondaryCta: "Talk about your firm",
      boardLabel: "Claim in progress · demo",
      boardTitle: "Electrical damage · Milan",
      boardStatus: "Inspection to be scheduled",
      boardNextLabel: "Next action",
      boardNext: "The policyholder chooses a slot in the portal",
      boardEvents: [
        "Assignment received",
        "Email linked",
        "Documents analysed",
        "Portal invitation",
        "Estimate to prepare",
      ],
      proof: "One claim, one source of truth.",
      systemsEyebrow: "Work no longer gets passed from hand to hand",
      systemsTitle: "The claim stays whole, even when an entire ecosystem works on it.",
      systemsIntro:
        "PerX connects the firm, policyholder and field network without making anyone chase updates across disconnected tools.",
      systems: [
        ["The firm", "Priorities, ownership, documents and calculations in the same dossier."],
        ["Communications", "Emails and calls become readable claim events—not clues to reconstruct."],
        ["The field", "CAT partners, availability and inspections enter the workflow exactly when needed."],
      ],
      journeyEyebrow: "One claim, in motion",
      journeyTitle: "From assignment to estimate, without losing the thread.",
      journeyBody:
        "A guided scenario shows how a single claim moves through the moments that usually live in separate inboxes, calls, spreadsheets and tools.",
      journeyCta: "Open the full journey",
      disclaimer: "Demonstration scenario with fictional data. No real claims.",
    },
    journey: {
      eyebrow: "A claim journey",
      title: "One claim. You take it from here.",
      intro:
        "A submersible pump stops after an electrical incident. Follow claim 26-123456 from appointment to closure and see how people and AI work together.",
      launch: "Start with the assignment",
      backHome: "Back to home",
      demo: "Demonstration interface · fictional data",
      stages: [
        {
          id: "assignment",
          label: "Assignment",
          title: "The dossier starts with direction.",
          actor: "Firm · PerX",
          copy: "Reference, policy, priority and owner sit together before the claim has a chance to fragment.",
          surfaceTitle: "New assignment",
          detail: "Electrical damage · standard priority",
        },
        {
          id: "email",
          label: "Email",
          title: "Email becomes part of the context.",
          actor: "Firm · Communications",
          copy: "The insurer’s email is linked to the claim with its attachments, sender and request, so anyone opening the dossier understands why it matters.",
          surfaceTitle: "Linked message",
          detail: "Insurer · assignment documentation",
        },
        {
          id: "call",
          label: "Call",
          title: "A call does not disappear when it ends.",
          actor: "Firm · Communications",
          copy: "The contact, outcome and next step remain in the claim history instead of being chased through personal reminders.",
          surfaceTitle: "Call with policyholder",
          detail: "Outcome · inspection window agreed",
        },
        {
          id: "field",
          label: "Inspection",
          title: "The field joins at the right moment.",
          actor: "CAT · PerX Lite",
          copy: "The CAT partner receives a clear stop in their day. The firm sees assignment, time window and status without asking for an update.",
          surfaceTitle: "Visit confirmed",
          detail: "Padua · 19 November · 10:00–12:00",
        },
        {
          id: "evidence",
          label: "Documents",
          title: "Evidence stays beside the decision.",
          actor: "Firm · Dossier",
          copy: "Photos, policy and documents enter the dossier organised by what they explain, not by where they arrived.",
          surfaceTitle: "Claim documents",
          detail: "7 items organised · 1 check open",
        },
        {
          id: "estimate",
          label: "Estimate",
          title: "The estimate closes the loop; it does not start another file.",
          actor: "Adjuster · Estimate",
          copy: "Claimed, assessed and payable amounts are read alongside cover, excess and the evidence that supports the reasoning.",
          surfaceTitle: "Estimate worksheet",
          detail: "Ready for adjuster review",
        },
      ],
      summary: "One claim, many people involved. Everyone has the right context when they need it.",
      next: "Next stage",
      previous: "Previous stage",
      closeCta: "See how it could work for your firm",
    },
    contact: {
      eyebrow: "Contact",
      title: "Let’s talk about how your firm works.",
      intro:
        "Tell us about your volumes, insurers and the parts of the process that currently create the most chasing. We will reply from info@perx.it.",
      name: "Name",
      namePlaceholder: "Full name",
      email: "Email",
      emailPlaceholder: "name@firm.com",
      company: "Firm",
      companyPlaceholder: "Firm name",
      message: "Message",
      messagePlaceholder: "Volumes, insurers, what you would like to see…",
      newsletter: "Receive PerX updates (optional)",
      submit: "Send enquiry",
      submitting: "Sending…",
      privacy: "We use your data to reply to your enquiry and, only if you choose, to send you updates.",
      sentTitle: "Enquiry sent",
      sentDescription: "We will reply shortly to the email address you provided.",
      fieldsTitle: "Check the fields",
      fieldsDescription: "Some information is not valid.",
      errorTitle: "Unable to send",
      errorDescription: "Try again later or email info@perx.it.",
      validation: {
        name: "Enter your name.",
        email: "Enter a valid email address.",
        message: "Write a short message.",
      },
    },
    footer: {
      tagline: "The operating system for adjusting firms.",
      journey: "The journey",
      privacy: "Privacy policy",
      cookies: "Cookie policy",
      madeBy: "Designed and developed by",
    },
    unsubscribe: {
      checking: "We are checking your link…",
      question: "Do you want to stop receiving PerX emails?",
      action: "Confirm unsubscribe",
      success: "Your subscription has been cancelled. You will not receive further PerX emails.",
      already: "Your subscription had already been cancelled.",
      invalid: "This link is invalid or has expired.",
      error: "We could not complete that action. Please try again later.",
      home: "Back to home",
    },
    notFound: {
      title: "This page does not exist.",
      body: "The link may no longer be available, or it may have been entered incorrectly.",
      home: "Go to home",
    },
    metadata: {
      title: "PerX — The operating system for adjusting firms",
      description:
        "PerX connects claims, communications, documents, CAT partners and estimates in one operating flow for adjusting firms.",
    },
  },
} as const;

export type MarketingCopy = (typeof marketing)[Locale];

export const getMarketingCopy = (locale: Locale): MarketingCopy => marketing[locale];
export const demoClaim = sharedClaim;
