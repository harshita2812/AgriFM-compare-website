import "@fontsource/inter/400.css";
import "@fontsource/inter/500.css";
import "@fontsource/inter/600.css";
import "@fontsource/inter/700.css";
import "../../../src/styles.css";
import "./provenance.css";
import "./dashboard-theme.css";

export const metadata = {
  title: "AgriFM Compare — Model evaluation for Indian agriculture",
  description: "A region-controlled research workflow for precision agriculture foundation models.",
};

export default function RootLayout({ children }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
