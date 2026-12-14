import type { Metadata } from "next";

import { Menu } from "@/components/Menu";
import "./globals.css";

export const metadata: Metadata = {
  title: "Voice Coach AI analytics",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body className="flex min-h-screen">
        <Menu />
        <main className="min-w-0 flex-1 px-8 py-6">{children}</main>
      </body>
    </html>
  );
}
