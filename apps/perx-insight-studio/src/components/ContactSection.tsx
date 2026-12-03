import { useState } from "react";
import Link from "next/link";
import { z } from "zod";
import { Button } from "@perx/ui/components/ui/button";
import { Checkbox } from "@perx/ui/components/ui/checkbox";
import { Input } from "@perx/ui/components/ui/input";
import { Label } from "@perx/ui/components/ui/label";
import { Textarea } from "@perx/ui/components/ui/textarea";
import { useToast } from "@/hooks/use-toast";
import { getMarketingCopy, localePath, type Locale } from "@/i18n/marketing";

export const ContactSection = ({ locale }: { locale: Locale }) => {
  const copy = getMarketingCopy(locale);
  const { toast } = useToast();
  const [formData, setFormData] = useState({ name: "", email: "", company: "", message: "", subscribeToNewsletter: false });
  const [honeypot, setHoneypot] = useState("");
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [isSubmitting, setIsSubmitting] = useState(false);
  const schema = z.object({ name: z.string().trim().min(1, copy.contact.validation.name).max(100), email: z.string().trim().email(copy.contact.validation.email).max(255), company: z.string().trim().max(200).optional(), message: z.string().trim().min(1, copy.contact.validation.message).max(1000), subscribeToNewsletter: z.boolean().default(false) });

  const handleSubmit = async (event: React.FormEvent) => {
    event.preventDefault(); setErrors({}); setIsSubmitting(true);
    try {
      const validated = schema.parse(formData);
      const response = await fetch("/api/contact", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ ...validated, locale, website: honeypot }) });
      if (!response.ok) throw new Error("contact_failed");
      toast({ title: copy.contact.sentTitle, description: copy.contact.sentDescription });
      setFormData({ name: "", email: "", company: "", message: "", subscribeToNewsletter: false });
    } catch (error) {
      if (error instanceof z.ZodError) { const nextErrors: Record<string, string> = {}; error.issues.forEach((issue) => { if (issue.path[0]) nextErrors[issue.path[0] as string] = issue.message; }); setErrors(nextErrors); toast({ title: copy.contact.fieldsTitle, description: copy.contact.fieldsDescription, variant: "destructive" }); }
      else { toast({ title: copy.contact.errorTitle, description: copy.contact.errorDescription, variant: "destructive" }); }
    } finally { setIsSubmitting(false); }
  };

  const change = (event: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => { const { name, value } = event.target; setFormData((previous) => ({ ...previous, [name]: value })); if (errors[name]) setErrors((previous) => ({ ...previous, [name]: "" })); };
  const fieldClass = (name: string) => `border-white/15 bg-white/5 text-white placeholder:text-white/35 ${errors[name] ? "border-destructive" : ""}`;

  return <section id="contatto" className="border-t border-white/10 bg-[var(--ink)] text-white"><div className="mx-auto grid max-w-7xl gap-12 px-6 py-16 md:grid-cols-[.9fr_1.1fr] md:gap-20 md:px-10 md:py-24"><div><p className="font-display text-xs font-semibold tracking-[.18em] text-[#f5a64a] uppercase">{copy.contact.eyebrow}</p><h2 className="mt-3 font-display text-3xl font-semibold tracking-[-.04em] md:text-4xl">{copy.contact.title}</h2><p className="mt-4 max-w-md text-base leading-relaxed text-white/60">{copy.contact.intro}</p></div><form onSubmit={handleSubmit} className="space-y-5"><input type="text" name="website" value={honeypot} onChange={(event) => setHoneypot(event.target.value)} tabIndex={-1} autoComplete="off" aria-hidden="true" className="hidden" /><div className="space-y-2"><Label htmlFor="name" className="text-white/80">{copy.contact.name} *</Label><Input id="name" name="name" value={formData.name} onChange={change} className={fieldClass("name")} placeholder={copy.contact.namePlaceholder} required />{errors.name && <p className="text-sm text-red-300">{errors.name}</p>}</div><div className="space-y-2"><Label htmlFor="email" className="text-white/80">{copy.contact.email} *</Label><Input id="email" name="email" type="email" value={formData.email} onChange={change} className={fieldClass("email")} placeholder={copy.contact.emailPlaceholder} required />{errors.email && <p className="text-sm text-red-300">{errors.email}</p>}</div><div className="space-y-2"><Label htmlFor="company" className="text-white/80">{copy.contact.company}</Label><Input id="company" name="company" value={formData.company} onChange={change} className={fieldClass("company")} placeholder={copy.contact.companyPlaceholder} /></div><div className="space-y-2"><Label htmlFor="message" className="text-white/80">{copy.contact.message} *</Label><Textarea id="message" name="message" value={formData.message} onChange={change} className={`min-h-28 ${fieldClass("message")}`} placeholder={copy.contact.messagePlaceholder} required />{errors.message && <p className="text-sm text-red-300">{errors.message}</p>}</div><div className="flex items-start gap-3"><Checkbox id="subscribeToNewsletter" checked={formData.subscribeToNewsletter} onCheckedChange={(checked) => setFormData((previous) => ({ ...previous, subscribeToNewsletter: checked === true }))} className="mt-1 border-white/30 data-[state=checked]:border-[#f5a64a] data-[state=checked]:bg-[#f5a64a]" /><Label htmlFor="subscribeToNewsletter" className="text-sm font-normal text-white/60">{copy.contact.newsletter}</Label></div><Button type="submit" className="rounded-full bg-[#f5a64a] px-5 text-[#102537] hover:bg-[#ffd083]" disabled={isSubmitting}>{isSubmitting ? copy.contact.submitting : copy.contact.submit}</Button><p className="text-xs text-white/40">{copy.contact.privacy}{" "}<Link href={localePath(locale, "privacy")} className="underline underline-offset-2 hover:text-white">{copy.footer.privacy}</Link></p></form></div></section>;
};
