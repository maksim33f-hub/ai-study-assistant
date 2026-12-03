export type ProcessingStatus = 'pending' | 'processing' | 'completed' | 'failed' | string;

export interface Book {
  id: string;
  title: string;
  original_filename?: string;
  page_count?: number;
  structure_source?: string;
  processing_status: ProcessingStatus;
  created_at?: string;
}

export interface Chapter {
  id: string;
  parent_id?: string | null;
  title: string;
  level: number;
  start_page: number;
  end_page: number;
  source?: string;
  sort_order?: number;
  children: Chapter[];
}

export interface SourceReference {
  id: string;
  chunk_id: string;
  label: string;
  page_number?: number;
  page_start?: number;
  page_end?: number;
  chapter_id?: string;
  chapter_title?: string;
  text?: string;
}

export interface SummarySection {
  id: string;
  title: string;
  content: string;
  chapter_id?: string;
  page_start?: number;
  page_end?: number;
  sources: SourceReference[];
}

export interface ChatMessage {
  id: string;
  role: 'user' | 'assistant';
  content: string;
  sources?: SourceReference[];
}

export interface ApiError extends Error {
  status?: number;
}
