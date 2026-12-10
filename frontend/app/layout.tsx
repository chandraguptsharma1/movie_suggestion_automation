import type { Metadata } from "next";
import "./globals.css";
import { StudioAuthGate } from "@/components/StudioAuthGate";

export const metadata: Metadata = {
  title: "Movie Suggestion Automation | Group Shorts Studio",
  description: "AI-driven thematic movie suggestions, Devanagari Hindi Shorts scripts, Cartesia voiceovers with Sarvam fallback, and viral Shiro Bro thumbnails.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en" className="dark">
      <body className="bg-slate-950 text-slate-100 antialiased">
        <StudioAuthGate>{children}</StudioAuthGate>
      </body>
    </html>
  );
}
