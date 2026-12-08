/// <reference types="vite/client" />

interface TelegramWebApp {
  initData: string;
  ready: () => void;
  expand: () => void;
  colorScheme?: "light" | "dark";
  setHeaderColor?: (color: string) => void;
  setBackgroundColor?: (color: string) => void;
  openInvoice?: (url: string, callback?: (status: string) => void) => void;
  HapticFeedback?: { impactOccurred: (style: string) => void };
}

interface Window {
  Telegram?: { WebApp?: TelegramWebApp };
  onTelegramAuth?: (user: Record<string, string | number>) => void;
}
