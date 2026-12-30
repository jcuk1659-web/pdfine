export type EditorBlock = {
  id: string;
  page_index: number;
  bbox: number[];
  text: string;
  translation: string;
  font_size: number;
  color: number[];
  bold: boolean;
  align: number;
  single_line: boolean;
  background: number[] | null;
  in_table: boolean;
  cover_source?: boolean;
};

export type Preview = {
  page: number;
  url: string;
};

export type PageMetric = {
  page: number;
  width: number;
  height: number;
};

export type UserMe = {
  id: number;
  pages_balance: number;
  telegram_linked: boolean;
  pro_editor_until: string | null;
  session_token: string;
};

export type PublicConfig = {
  telegram_bot_username: string;
  telegram_bonus_pages: number;
  guest_free_pages: number;
  payments_enabled?: boolean;
};

export type DocumentPayload = {
  document_id: number;
  filename: string;
  total_pages: number;
  translated_pages: number;
  pages_balance?: number;
  blocks: EditorBlock[];
  previews: Preview[];
  original_previews: Preview[];
  layout_previews?: Preview[];
  pages: PageMetric[];
  download_url?: string;
  truncated?: boolean;
  profile?: string;
  status?: string;
  charged_pages?: number;
  pages_due?: number;
  error_message?: string;
};
