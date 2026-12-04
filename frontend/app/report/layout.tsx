import type { Metadata } from "next";

// A report holds one visitor's data: never indexed, never followed.
export const metadata: Metadata = { title: "Your briefing", robots: { index: false, follow: false } };

export default function ReportLayout({ children }: { children: React.ReactNode }) {
  return children;
}
