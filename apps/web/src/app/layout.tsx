import type { Metadata } from "next";
import localFont from "next/font/local";
import "./globals.css";
import { Providers } from "@/components/Providers";
import { LayoutShell } from "@/components/LayoutShell";

// A mesma letra do site, em arquivo local (licença em fonts/LICENCA-ARCHIVO.txt).
const archivo = localFont({ src: "./fonts/archivo.woff2", weight: "100 900", variable: "--font-archivo" });

export const metadata: Metadata = {
  title: "GrowAds Painel",
  description: "GrowAds Painel, por WPRaiz: conecte seu site WordPress e gere conteúdo com IA.",
  applicationName: "GrowAds Painel",
  robots: { index: false, follow: false },
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="pt-BR" className={archivo.variable}>
      <body className="antialiased min-h-screen">
        <Providers>
          <LayoutShell>{children}</LayoutShell>
        </Providers>
      </body>
    </html>
  );
}
