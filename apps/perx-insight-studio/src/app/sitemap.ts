import type { MetadataRoute } from "next";
import { localePath, locales } from "@/i18n/marketing";

const SITE = "https://perx.it";
const pages = ["home", "journey", "privacy", "cookies"] as const;

export default function sitemap(): MetadataRoute.Sitemap {
  return pages.flatMap((page) => {
    const languages = Object.fromEntries(locales.map((locale) => [locale, `${SITE}${localePath(locale, page)}`]));
    return locales.map((locale) => ({ url: languages[locale], alternates: { languages } }));
  });
}
