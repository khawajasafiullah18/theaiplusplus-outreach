/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        ink: {
          950: "#08090C",
          900: "#0B0C10",
          850: "#0F1116",
          800: "#12141A",
          750: "#16181F",
          700: "#1B1E26",
          600: "#232734",
          500: "#2E3342",
        },
        muted: { DEFAULT: "#8B92A5", dim: "#616779" },
        accent: { DEFAULT: "#6E8BFF", soft: "#8FA5FF", dark: "#4A66E0" },
        ok: "#35D399",
        warn: "#F5B942",
        bad: "#F87171",
      },
      fontFamily: {
        sans: [
          "Inter", "-apple-system", "BlinkMacSystemFont", "Segoe UI", "Roboto",
          "Helvetica Neue", "Arial", "sans-serif",
        ],
        mono: ["ui-monospace", "SFMono-Regular", "JetBrains Mono", "Consolas", "monospace"],
      },
      borderRadius: { xl: "0.875rem", "2xl": "1.125rem" },
      boxShadow: {
        card: "0 1px 0 0 rgba(255,255,255,0.03) inset, 0 8px 24px -12px rgba(0,0,0,0.6)",
        glow: "0 0 0 1px rgba(110,139,255,0.25), 0 8px 32px -8px rgba(110,139,255,0.35)",
        lift: "0 18px 40px -18px rgba(0,0,0,0.85), 0 0 0 1px rgba(255,255,255,0.04) inset",
        orb: "0 0 40px -6px rgba(110,139,255,0.55), 0 0 90px -30px rgba(110,139,255,0.6)",
        okOrb: "0 0 40px -6px rgba(53,211,153,0.5), 0 0 90px -30px rgba(53,211,153,0.55)",
      },
      keyframes: {
        fadeUp: { "0%": { opacity: 0, transform: "translateY(6px)" }, "100%": { opacity: 1, transform: "none" } },
        pulseDot: { "0%,100%": { opacity: 1 }, "50%": { opacity: 0.35 } },
        shimmer: { "100%": { transform: "translateX(100%)" } },
        slideIn: { "0%": { opacity: 0, transform: "translateX(-4px)" }, "100%": { opacity: 1, transform: "none" } },

        /* --- motion library --- */
        rise: {
          "0%": { opacity: 0, transform: "translateY(16px) scale(0.97)" },
          "100%": { opacity: 1, transform: "none" },
        },
        float: {
          "0%,100%": { transform: "translateY(0)" },
          "50%": { transform: "translateY(-6px)" },
        },
        floatSlow: {
          "0%,100%": { transform: "translateY(0) rotate(0deg)" },
          "50%": { transform: "translateY(-9px) rotate(1.2deg)" },
        },
        orbit: {
          "0%": { transform: "rotate(0deg) translateX(var(--orbit-r, 34px)) rotate(0deg)" },
          "100%": { transform: "rotate(360deg) translateX(var(--orbit-r, 34px)) rotate(-360deg)" },
        },
        spinSlow: { "0%": { transform: "rotate(0deg)" }, "100%": { transform: "rotate(360deg)" } },
        spinRing: {
          "0%": { transform: "rotateX(66deg) rotateZ(0deg)" },
          "100%": { transform: "rotateX(66deg) rotateZ(360deg)" },
        },
        counterSpin: {
          "0%": { transform: "rotateX(-66deg) rotateZ(0deg)" },
          "100%": { transform: "rotateX(-66deg) rotateZ(-360deg)" },
        },
        glowPulse: {
          "0%,100%": { opacity: 0.45, transform: "scale(1)" },
          "50%": { opacity: 0.95, transform: "scale(1.07)" },
        },
        sweep: {
          "0%": { transform: "translateX(-130%)" },
          "100%": { transform: "translateX(230%)" },
        },
        beam: {
          "0%": { opacity: 0, transform: "scaleY(0.2)" },
          "35%": { opacity: 1, transform: "scaleY(1)" },
          "100%": { opacity: 0, transform: "scaleY(1)" },
        },
        ping: {
          "0%": { transform: "scale(0.85)", opacity: 0.7 },
          "80%,100%": { transform: "scale(2.1)", opacity: 0 },
        },
        travel: {
          "0%": { left: "0%", opacity: 0 },
          "10%": { opacity: 1 },
          "90%": { opacity: 1 },
          "100%": { left: "100%", opacity: 0 },
        },
        ticker: {
          "0%": { transform: "translateY(100%)", opacity: 0 },
          "100%": { transform: "translateY(0)", opacity: 1 },
        },
        /* Wrong password on the login card: a short, readable nudge. */
        shake: {
          "0%,100%": { transform: "translateX(0)" },
          "15%": { transform: "translateX(-6px)" },
          "30%": { transform: "translateX(5px)" },
          "45%": { transform: "translateX(-4px)" },
          "60%": { transform: "translateX(3px)" },
          "75%": { transform: "translateX(-2px)" },
        },
        gridDrift: {
          "0%": { backgroundPosition: "0 0, 0 0" },
          "100%": { backgroundPosition: "44px 44px, 44px 44px" },
        },
      },
      animation: {
        fadeUp: "fadeUp 0.35s ease-out both",
        pulseDot: "pulseDot 1.6s ease-in-out infinite",
        shimmer: "shimmer 1.6s infinite",
        slideIn: "slideIn 0.25s ease-out both",

        rise: "rise 0.5s cubic-bezier(0.16,1,0.3,1) both",
        float: "float 3.6s ease-in-out infinite",
        floatSlow: "floatSlow 6s ease-in-out infinite",
        orbit: "orbit 7s linear infinite",
        spinSlow: "spinSlow 22s linear infinite",
        spinRing: "spinRing 9s linear infinite",
        counterSpin: "counterSpin 13s linear infinite",
        glowPulse: "glowPulse 2.6s ease-in-out infinite",
        sweep: "sweep 2.4s cubic-bezier(0.4,0,0.2,1) infinite",
        beam: "beam 1.8s ease-out infinite",
        ping: "ping 2s cubic-bezier(0,0,0.2,1) infinite",
        travel: "travel 2.6s ease-in-out infinite",
        ticker: "ticker 0.35s ease-out both",
        shake: "shake 0.42s cubic-bezier(0.36,0.07,0.19,0.97) both",
        gridDrift: "gridDrift 18s linear infinite",
      },
    },
  },
  plugins: [],
};
