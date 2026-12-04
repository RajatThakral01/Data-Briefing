import type { Config } from "tailwindcss";

// Colours come from CSS variables (app/globals.css). color-mix lets Tailwind's opacity modifiers work on them
// (bg-subtle/60, bg-ink-1/20); a plain var() would make those classes produce no CSS at all.
const v = (name: string) => `color-mix(in srgb, var(--${name}) calc(<alpha-value> * 100%), transparent)`;

const config: Config = {
  content: ["./app/**/*.{ts,tsx}", "./components/**/*.{ts,tsx}", "./lib/**/*.{ts,tsx}"],
  theme: {
    fontSize: {
      xs: ["12px", { lineHeight: "16px" }],
      sm: ["14px", { lineHeight: "20px" }],
      base: ["16px", { lineHeight: "26px" }],
      lg: ["18px", { lineHeight: "28px" }],
      xl: ["22px", { lineHeight: "30px" }],
      "2xl": ["28px", { lineHeight: "36px", letterSpacing: "-0.01em" }],
      "3xl": ["36px", { lineHeight: "44px", letterSpacing: "-0.015em" }],
      kpi: ["44px", { lineHeight: "48px", letterSpacing: "-0.02em" }],
    },
    extend: {
      fontFamily: {
        sans: ["var(--font-geist)", "system-ui", "-apple-system", "Segoe UI", "sans-serif"],
        mono: ["var(--font-geist-mono)", "ui-monospace", "monospace"],
      },
      colors: {
        page: v("page"),
        card: v("card"),
        subtle: v("subtle"),
        ink: { 1: v("ink-1"), 2: v("ink-2"), 3: v("ink-3") },
        line: { DEFAULT: v("line"), strong: v("line-strong") },
        accent: { DEFAULT: v("accent"), hover: v("accent-hover"), wash: v("accent-wash") },
        good: { DEFAULT: v("good"), wash: v("good-wash") },
        bad: { DEFAULT: v("bad"), wash: v("bad-wash") },
        warn: { DEFAULT: v("warn"), wash: v("warn-wash") },
      },
      borderRadius: { control: "6px", card: "10px" },
      boxShadow: {
        panel: "0 12px 40px -8px rgba(26, 26, 26, 0.18), 0 2px 6px rgba(26, 26, 26, 0.06)",
      },
      maxWidth: { prose: "760px", report: "1200px" },
      keyframes: {
        "slide-in": { from: { transform: "translateX(100%)" }, to: { transform: "translateX(0)" } },
        "fade-in": { from: { opacity: "0" }, to: { opacity: "1" } },
      },
      animation: {
        "slide-in": "slide-in 220ms cubic-bezier(0.2, 0.8, 0.2, 1)",
        "fade-in": "fade-in 160ms ease-out",
      },
    },
  },
  plugins: [],
};

export default config;
