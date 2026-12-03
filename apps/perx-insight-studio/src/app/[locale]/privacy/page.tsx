/* eslint-disable react-refresh/only-export-components -- App Router requires route metadata exports. */
import type { Metadata } from "next";
import { notFound } from "next/navigation";
import App from "@/App";
import { legal } from "@/content/legal";
import { isLocale, localePath } from "@/i18n/marketing";

type Props = { params: Promise<{ locale: string }> };

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const { locale } = await params;
  if (!isLocale(locale)) return {};
  return {
    title: `${legal[locale].privacy.title} — PerX`,
    alternates: {
      canonical: localePath(locale, "privacy"),
      languages: { it: localePath("it", "privacy"), en: localePath("en", "privacy") },
    },
  };
}

export default async function PrivacyPage({ params }: Props) {
  const { locale } = await params;
  if (!isLocale(locale)) notFound();

  return <App locale={locale} page="privacy" />;
}
