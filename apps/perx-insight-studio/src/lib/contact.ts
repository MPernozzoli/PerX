import { z } from "zod";

const CRM_URL = "https://pynkstudio.eu/api/tenant/pynkstudio/contact";
const RESEND_URL = "https://api.resend.com/emails";
const FROM = "PerX <info@perx.it>";
const TEAM = "info@perx.it";
const SITE = "https://perx.it";

export const contactSchema = z.object({
  name: z.string().trim().min(1).max(100),
  email: z.string().trim().toLowerCase().email().max(255),
  company: z.string().trim().max(160).default(""),
  message: z.string().trim().min(1).max(1000),
  subscribeToNewsletter: z.boolean().default(false),
  locale: z.enum(["it", "en"]).default("it"),
  // Honeypot: invisibile nel form, compilato solo dai bot.
  website: z.string().max(200).default(""),
});

export type Contact = z.infer<typeof contactSchema>;

type Options = { fetchImpl?: typeof fetch; resendKey?: string; crmUrl?: string; now?: Date };

const escapeHtml = (value: string) =>
  value.replace(/[&<>"']/g, (char) => `&#${char.charCodeAt(0)};`);

const paragraph = (value: string) => `<p>${escapeHtml(value).replace(/\n/g, "<br />")}</p>`;

const COPY = {
  it: {
    subject: "Abbiamo ricevuto la tua richiesta · PerX",
    preheader: "Grazie per averci scritto: ti risponderemo al più presto.",
    title: "Richiesta ricevuta",
    greeting: (name: string) => `Ciao ${name},`,
    body: "grazie per averci scritto. Abbiamo ricevuto la tua richiesta e ti risponderemo al più presto a questo indirizzo.",
    quote: "Il tuo messaggio",
    cta: "Segui un sinistro dimostrativo",
    path: "/it/come-funziona",
    signature: "Il team PerX",
    footer: "Ricevi questa email perché hai compilato il modulo di contatto su perx.it.",
    privacy: "Informativa privacy",
  },
  en: {
    subject: "We have received your request · PerX",
    preheader: "Thanks for getting in touch: we will reply shortly.",
    title: "Request received",
    greeting: (name: string) => `Hi ${name},`,
    body: "thanks for getting in touch. We have received your request and will reply shortly to this address.",
    quote: "Your message",
    cta: "Follow a demo claim",
    path: "/en/how-it-works",
    signature: "The PerX team",
    footer: "You are receiving this email because you filled in the contact form on perx.it.",
    privacy: "Privacy notice",
  },
};

export function confirmationEmail(contact: Contact) {
  const copy = COPY[contact.locale];
  const privacy = `${SITE}/${contact.locale}/privacy`;
  const message = escapeHtml(contact.message).replace(/\n/g, "<br />");
  const font = "font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Helvetica,Arial,sans-serif";
  const html = `<!DOCTYPE html>
<html lang="${contact.locale}">
<head><meta charset="utf-8" /><meta name="viewport" content="width=device-width, initial-scale=1" /><title>${copy.subject}</title></head>
<body style="margin:0;padding:0;background:#f3f6f7;">
<div style="display:none;max-height:0;overflow:hidden;">${copy.preheader}</div>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#f3f6f7;"><tr><td align="center" style="padding:32px 16px;">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:560px;background:#ffffff;border:1px solid #dde5e8;border-radius:16px;overflow:hidden;${font};">
<tr><td style="background:#0a1a29;padding:28px 32px;">
<table role="presentation" cellpadding="0" cellspacing="0"><tr><td><img src="${SITE}/perx-logo-email.png" width="40" height="40" alt="" style="display:block;border-radius:10px;" /></td><td style="padding-left:12px;color:#ffffff;font-size:20px;font-weight:600;${font};">PerX</td></tr></table>
<h1 style="margin:24px 0 0;color:#ffffff;font-size:28px;line-height:1.2;font-weight:600;letter-spacing:-0.5px;">${copy.title}</h1>
</td></tr>
<tr><td style="padding:32px;color:#102537;font-size:16px;line-height:1.6;">
<p style="margin:0 0 12px;">${escapeHtml(copy.greeting(contact.name))}</p>
<p style="margin:0 0 24px;">${copy.body}</p>
<div style="border-left:3px solid #f5a64a;background:#f7f9fa;padding:16px 20px;border-radius:0 8px 8px 0;">
<p style="margin:0 0 6px;font-size:11px;font-weight:700;letter-spacing:1.5px;text-transform:uppercase;color:#5b6f7d;">${copy.quote}</p>
<p style="margin:0;font-size:15px;">${message}</p>
</div>
<p style="margin:28px 0;"><a href="${SITE}${copy.path}" style="display:inline-block;background:#f5a64a;color:#102537;text-decoration:none;font-size:15px;font-weight:600;padding:12px 22px;border-radius:999px;">${copy.cta} &rarr;</a></p>
<p style="margin:0;">${copy.signature}</p>
</td></tr>
<tr><td style="border-top:1px solid #e6ecef;padding:20px 32px;color:#7b8b96;font-size:12px;line-height:1.6;">
${copy.footer}<br /><a href="${privacy}" style="color:#5b6f7d;">${copy.privacy}</a> &middot; <a href="mailto:${TEAM}" style="color:#5b6f7d;">${TEAM}</a>
</td></tr>
</table>
</td></tr></table>
</body>
</html>`;
  const text = [copy.greeting(contact.name), copy.body, `${copy.quote}:\n${contact.message}`, copy.signature, `${copy.privacy}: ${privacy}`].join("\n\n");
  return { subject: copy.subject, html, text };
}

async function saveLead(contact: Contact, { fetchImpl = fetch, crmUrl = CRM_URL, now = new Date() }: Options) {
  const consent = contact.subscribeToNewsletter
    ? `\n\nConsenso agli aggiornamenti PerX: sì (${now.toISOString()}, lingua ${contact.locale})`
    : "";
  const response = await fetchImpl(crmUrl, {
    method: "POST",
    headers: { "content-type": "application/json" },
    signal: AbortSignal.timeout(10_000),
    body: JSON.stringify({
      name: contact.name,
      email: contact.email,
      company: contact.company,
      subject: "Richiesta dal sito PerX",
      message: `${contact.message}${consent}`,
      source: "perx-site",
      interests: contact.subscribeToNewsletter ? ["PerX", "Aggiornamenti PerX"] : ["PerX"],
    }),
  });
  if (!response.ok) throw new Error(`crm_${response.status}`);
}

async function sendEmail(email: { to: string; replyTo: string; subject: string; html: string; text?: string }, { fetchImpl = fetch, resendKey }: Options) {
  if (!resendKey) throw new Error("resend_unconfigured");
  const response = await fetchImpl(RESEND_URL, {
    method: "POST",
    headers: { authorization: `Bearer ${resendKey}`, "content-type": "application/json" },
    signal: AbortSignal.timeout(10_000),
    body: JSON.stringify({ from: FROM, to: [email.to], reply_to: email.replyTo, subject: email.subject, html: email.html, text: email.text }),
  });
  if (!response.ok) throw new Error(`resend_${response.status}`);
}

const logFailure = (step: string) => (error: unknown) => {
  console.error(`[contact] ${step} failed:`, error instanceof Error ? error.message : "unknown");
  return false;
};

/**
 * La richiesta è accettata se almeno il CRM o l'avviso interno la ricevono: solo allora
 * parte la conferma a chi ha scritto.
 */
export async function handleContact(contact: Contact, options: Options): Promise<boolean> {
  const saved = await saveLead(contact, options).then(() => true, logFailure("crm"));
  const notified = await sendEmail(
    {
      to: TEAM,
      replyTo: contact.email,
      subject: `${saved ? "" : "[NON SALVATA NEL CRM] "}Richiesta dal sito PerX: ${contact.name}`,
      html: [`Nome: ${contact.name}`, `Email: ${contact.email}`, `Studio: ${contact.company || "—"}`, `Aggiornamenti: ${contact.subscribeToNewsletter ? "sì" : "no"}`, contact.message].map(paragraph).join(""),
    },
    options,
  ).then(() => true, logFailure("notification"));
  if (!saved && !notified) return false;
  await sendEmail({ to: contact.email, replyTo: TEAM, ...confirmationEmail(contact) }, options).catch(logFailure("confirmation"));
  return true;
}
