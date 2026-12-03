import Link from "next/link";
import { getMarketingCopy, localePath, type Locale } from "@/i18n/marketing";

const NotFound = ({ locale }: { locale: Locale }) => {
  const copy = getMarketingCopy(locale);
  return (
    <main className="flex min-h-screen items-center justify-center bg-[#0a1a29] px-6 text-center text-white"><div className="max-w-lg"><p className="font-mono text-sm text-[#a8f1dc]">404</p><h1 className="mt-4 font-display text-4xl font-semibold tracking-tight md:text-5xl">{copy.notFound.title}</h1><p className="mt-5 text-base leading-relaxed text-white/65">{copy.notFound.body}</p><Link href={localePath(locale, "home")} className="mt-8 inline-flex rounded-full bg-[#f5a64a] px-5 py-3 text-sm font-semibold text-[#102537] transition hover:bg-[#ffd083]">{copy.notFound.home}</Link></div></main>
  );
};

export default NotFound;
