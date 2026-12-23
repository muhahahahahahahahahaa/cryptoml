import "./globals.css";
import { Shell } from "@/ui";
export const metadata = {
  title: "CryptoML · Spot Research",
  icons: { icon: "/mark.svg" },
};
export default function Layout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" suppressHydrationWarning>
      <body>
        <Shell>{children}</Shell>
      </body>
    </html>
  );
}
