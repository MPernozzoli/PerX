/* eslint-disable react-refresh/only-export-components -- App Router requires route metadata exports. */
import type { Metadata } from "next";
import { notFound } from "next/navigation";
import App from "@/App";
import { isLocale, localePath } from "@/i18n/marketing";

export async function generateMetadata({ params }: { params: Promise<{ locale: string }> }): Promise<Metadata> {
  const { locale } = await params;
  if (!isLocale(locale)) return {};
  return {
    alternates: {
      canonical: localePath(locale, "home"),
      languages: { it: localePath("it", "home"), en: localePath("en", "home") },
    },
  };
}

export default async function LocalizedHome({
  params,
}: {
  params: Promise<{ locale: string }>;
}) {
  const { locale } = await params;
  if (!isLocale(locale)) notFound();

  return <App locale={locale} page="home" />;
}
