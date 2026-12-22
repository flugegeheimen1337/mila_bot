export type PublicSettings = {
  app_name: string;
  app_subtitle: string;
  support_contact: string;
  support_url: string;
  logo_url: string | null;
  bot_username: string;
  display_timezone: string;
  colors: Record<string, string>;
  features: {
    mock_payments: boolean;
    stars: boolean;
    yookassa: boolean;
    payhot: boolean;
    dev_login: boolean;
  };
  documents: { code: string; title: string }[];
};

export type PackageGrant = {
  id: string;
  title: string;
  credits_total: number;
  credits_remaining: number;
  status: string;
  purchased_at: string;
  expires_at: string;
  duration_months: number;
  price_minor: number;
  currency: string;
  source: string;
};

export type Me = {
  id: string;
  telegram_id: number;
  username: string | null;
  first_name: string;
  last_name: string | null;
  photo_url: string | null;
  email: string | null;
  balance: number;
  nearest_expiry: string | null;
  notifications: { expiry: boolean; new_materials: boolean; burn: boolean };
  library_count: number;
  packages: PackageGrant[];
};

export type Category = {
  id: string;
  parent_id: string | null;
  slug: string;
  title: string;
  title_en: string;
  description: string;
  description_en: string;
  sort_order: number;
  materials_count: number;
};

export type MaterialCard = {
  id: string;
  slug: string;
  title: string;
  title_en: string;
  summary: string;
  summary_en: string;
  content_outline: string;
  content_outline_en: string;
  status: string;
  is_featured: boolean;
  published_at: string | null;
  is_new: boolean;
  has_access: boolean;
  cover_url: string | null;
  category: { id: string; slug: string; title: string; title_en: string } | null;
  tags: { slug: string; name: string }[];
};

export type MaterialDetail = MaterialCard & {
  favorite: boolean;
  gallery_count: number;
  body_html: string | null;
  body_html_en: string | null;
  gallery: { id: string; url: string; thumb_url: string | null; kind: string; caption: string }[];
};

export type Offer = {
  id: string;
  title: string;
  description: string;
  credits: number;
  duration_months: number;
  price_rub_kopecks: number;
  price_xtr: number;
  is_recommended: boolean;
};

export type Order = {
  id: string;
  status: string;
  provider: string;
  amount_minor: number;
  currency: string;
  title: string;
  credits: number;
  confirmation_url: string | null;
  payment_id: string | null;
  created_at: string;
  paid_at: string | null;
};

export type Page<T> = { items: T[]; total: number; page: number; page_size: number };
