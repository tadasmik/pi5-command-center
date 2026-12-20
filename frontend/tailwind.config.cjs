module.exports = {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        noc: {
          bg: "#0b0f17",
          card: "#121826",
          line: "#243044",
          text: "#e8eef7",
          muted: "#8ea0b8",
          accent: "#5eead4",
          ok: "#3dd68c",
          warn: "#f5b942",
          alert: "#f07178",
        },
      },
    },
  },
  plugins: [],
};
