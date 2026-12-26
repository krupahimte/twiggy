import type { Metadata, Viewport } from "next";
import { Inter, JetBrains_Mono } from "next/font/google";
import type { ReactNode } from "react";
import { t } from "@/lib/strings";
import "./globals.css";
import { Providers } from "./providers";

// Downloaded when the app is built and served from our own address.
const inter = Inter({ subsets: ["latin", "latin-ext"], variable: "--font-inter" });
const mono = JetBrains_Mono({
  subsets: ["latin"],
  variable: "--font-jetbrains-mono",
  preload: false,
});

export const metadata: Metadata = {
  title: { default: t.title, template: `%s · ${t.brand}` },
  description: t.description,
};

export const viewport: Viewport = {
  colorScheme: "light dark",
  // The composer stays above the phone's keyboard.
  interactiveWidget: "resizes-content",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en-IN" className={`${inter.variable} ${mono.variable}`}>
      <body>
        <a
          href="#content"
          className="fixed top-2 left-2 z-(--z-modal) -translate-y-20 rounded-md bg-bg px-3 py-2 shadow-2 focus:translate-y-0"
        >
          {t.skipToContent}
        </a>
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
