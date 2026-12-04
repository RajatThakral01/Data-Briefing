import { ImageResponse } from "next/og";
import { BRAND } from "@/lib/brand";

export const alt = `${BRAND.name}: ${BRAND.tagline}`;
export const size = { width: 1200, height: 630 };
export const contentType = "image/png";

// Monthly revenue shape for the illustration; the last bar is the highlighted month.
const BARS = [42, 48, 45, 53, 58, 55, 63, 61, 70, 76, 72, 88];

export default function OpengraphImage() {
  return new ImageResponse(
    (
      <div style={{ display: "flex", width: "100%", height: "100%", background: "#f7f5f0", padding: 72, fontFamily: "sans-serif" }}>
        <div style={{ display: "flex", flexDirection: "column", justifyContent: "space-between", width: 620 }}>
          <div style={{ display: "flex", alignItems: "center", gap: 16 }}>
            <svg width="56" height="56" viewBox="0 0 32 32">
              <rect x="3" y="3" width="26" height="26" rx="7" fill="#2b5fd9" />
              <path d="M9 21.5 14 16l3.5 3L23 11.5" fill="none" stroke="#fff" strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round" />
            </svg>
            <div style={{ fontSize: 34, fontWeight: 700, color: "#1a1a1a" }}>{BRAND.name}</div>
          </div>
          <div style={{ display: "flex", flexDirection: "column", gap: 24 }}>
            <div style={{ fontSize: 64, fontWeight: 700, lineHeight: 1.08, color: "#1a1a1a", letterSpacing: -1.5 }}>{BRAND.tagline}</div>
            <div style={{ fontSize: 28, color: "#5c5a55", lineHeight: 1.35 }}>
              Headline numbers, what changed, what&apos;s driving it and what to do next, in plain words.
            </div>
          </div>
        </div>
        <div
          style={{
            display: "flex",
            flexDirection: "column",
            marginLeft: "auto",
            width: 400,
            background: "#fff",
            border: "1px solid #e6e2d9",
            borderRadius: 20,
            padding: 32,
            gap: 8,
          }}
        >
          <div style={{ fontSize: 20, color: "#6f6c64" }}>Revenue, INR</div>
          <div style={{ fontSize: 52, fontWeight: 700, color: "#1a1a1a" }}>1.96 Cr</div>
          <div style={{ display: "flex", alignItems: "center", gap: 8, fontSize: 20, color: "#1d7a3a" }}>
            <svg width="14" height="12" viewBox="0 0 14 12">
              <path d="M7 0 14 12H0Z" fill="#1d7a3a" />
            </svg>
            4.9% on last year
          </div>
          <div style={{ display: "flex", alignItems: "flex-end", gap: 7, height: 250, marginTop: "auto" }}>
            {BARS.map((h, i) => (
              <div
                key={i}
                style={{
                  width: 20,
                  height: `${h}%`,
                  background: i === BARS.length - 1 ? "#2b5fd9" : "#b9c9ef",
                  borderRadius: "4px 4px 0 0",
                }}
              />
            ))}
          </div>
        </div>
      </div>
    ),
    size,
  );
}
