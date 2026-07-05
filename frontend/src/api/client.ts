/**
 * Typed API client for the AI Due Diligence Copilot backend (FastAPI).
 *
 * Base URL resolution:
 *   1. VITE_API_URL if provided (production / explicit backend).
 *   2. Otherwise "/api", which the Vite dev server proxies to the backend.
 *
 * The client speaks the backend wire contract (types/wire.ts) on the network
 * and returns friendly view-models (types/index.ts) via lib/adapt.ts, so UI
 * code never deals with transport shapes. Input is validated here — the only
 * place the app touches the network.
 */

import type {
  AnalysisResult,
  ApiError,
  ChatResponse,
  Citation,
  DocumentMeta,
  ExportFormat,
  Metrics,
} from '@/types';
import type {
  WireAnalyzeResponse,
  WireChatMessage,
  WireChatRequest,
  WireChatResponse,
  WireHealthResponse,
  WireMetricsResponse,
  WireReportResponse,
  WireUploadResponse,
} from '@/types/wire';
import { adaptAnalysis, adaptCitation, adaptDocument, adaptMetrics } from '@/lib/adapt';

const RAW_BASE = import.meta.env.VITE_API_URL?.trim();
export const API_BASE = RAW_BASE && RAW_BASE.length > 0 ? RAW_BASE.replace(/\/$/, '') : '/api';

function url(path: string): string {
  return `${API_BASE}${path.startsWith('/') ? path : `/${path}`}`;
}

async function toApiError(res: Response): Promise<ApiError> {
  let detail: unknown;
  let message = `Request failed with status ${res.status}`;
  try {
    const body = await res.json();
    detail = body;
    if (body && typeof body === 'object') {
      const b = body as Record<string, unknown>;
      const d = b.detail ?? b.error ?? b.message;
      if (typeof d === 'string') message = d;
    }
  } catch {
    try {
      const text = await res.text();
      if (text) message = text;
    } catch {
      /* ignore secondary parse failure */
    }
  }
  return { status: res.status, message, detail };
}

interface RequestOptions {
  signal?: AbortSignal;
  timeoutMs?: number;
}

const DEFAULT_TIMEOUT_MS = 120_000;

async function request<T>(path: string, init: RequestInit, options: RequestOptions = {}): Promise<T> {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), options.timeoutMs ?? DEFAULT_TIMEOUT_MS);
  if (options.signal) {
    if (options.signal.aborted) controller.abort();
    else options.signal.addEventListener('abort', () => controller.abort(), { once: true });
  }
  try {
    const res = await fetch(url(path), { ...init, signal: controller.signal });
    if (!res.ok) throw await toApiError(res);
    if (res.status === 204) return undefined as T;
    const contentType = res.headers.get('content-type') ?? '';
    if (contentType.includes('application/json')) return (await res.json()) as T;
    return (await res.text()) as unknown as T;
  } catch (err) {
    if (err && typeof err === 'object' && 'status' in err) throw err as ApiError;
    if (err instanceof DOMException && err.name === 'AbortError') {
      throw { status: 0, message: 'Request aborted or timed out' } satisfies ApiError;
    }
    throw { status: 0, message: err instanceof Error ? err.message : 'Network error' } satisfies ApiError;
  } finally {
    clearTimeout(timeout);
  }
}

function jsonInit(method: string, body?: unknown): RequestInit {
  return {
    method,
    headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  };
}

// --- view-model return shapes ----------------------------------------------

export interface UploadResult {
  sessionId: string;
  documents: DocumentMeta[];
  ingestedCount: number;
  failedCount: number;
}

export interface ExportResult {
  filename: string;
  blob?: Blob;
  downloadUrl?: string;
}

export interface HealthResult {
  status: string;
  version?: string;
}

export const api = {
  async health(options?: RequestOptions): Promise<HealthResult> {
    const res = await request<WireHealthResponse>('/health', { method: 'GET' }, options);
    return { status: res.status, version: res.version };
  },

  async metrics(options?: RequestOptions): Promise<Metrics> {
    const res = await request<WireMetricsResponse>('/metrics', { method: 'GET' }, options);
    return adaptMetrics(res);
  },

  /** Upload one or more documents (multipart). Returns the new/continuing session id. */
  async upload(files: File[], sessionId?: string | null, options?: RequestOptions): Promise<UploadResult> {
    if (!files.length) throw { status: 400, message: 'No files selected' } satisfies ApiError;
    const form = new FormData();
    for (const file of files) form.append('files', file, file.name);
    if (sessionId) form.append('session_id', sessionId);
    const res = await request<WireUploadResponse>('/upload', { method: 'POST', body: form }, options);
    return {
      sessionId: res.session_id,
      documents: (res.documents ?? []).map(adaptDocument),
      ingestedCount: res.ingested_count ?? 0,
      failedCount: res.failed_count ?? 0,
    };
  },

  /** Ask a question over the data room. */
  async chat(
    params: { message: string; history: WireChatMessage[]; sessionId?: string | null; topK?: number },
    options?: RequestOptions,
  ): Promise<ChatResponse> {
    const trimmed = params.message.trim();
    if (!trimmed) throw { status: 400, message: 'Message is empty' } satisfies ApiError;
    const payload: WireChatRequest = {
      session_id: params.sessionId ?? null,
      message: trimmed,
      history: params.history,
      top_k: params.topK ?? 8,
    };
    const res = await request<WireChatResponse>('/chat', jsonInit('POST', payload), {
      ...options,
      timeoutMs: options?.timeoutMs ?? 180_000,
    });
    return { answer: res.answer, citations: (res.citations ?? []).map(adaptCitation) as Citation[] };
  },

  /** Run the full due diligence analysis over an uploaded session. */
  async analyze(
    params: { sessionId: string; companyName?: string; focusAreas?: string[] },
    options?: RequestOptions,
  ): Promise<AnalysisResult> {
    if (!params.sessionId) throw { status: 400, message: 'Upload documents before running analysis' } satisfies ApiError;
    const res = await request<WireAnalyzeResponse>(
      '/analyze',
      jsonInit('POST', {
        session_id: params.sessionId,
        company_name: params.companyName ?? null,
        focus_areas: params.focusAreas ?? [],
      }),
      { ...options, timeoutMs: options?.timeoutMs ?? 300_000 },
    );
    return adaptAnalysis(res);
  },

  /** Fetch a generated investment report by id (raw wire report). */
  async report(id: string, options?: RequestOptions): Promise<WireReportResponse['report']> {
    if (!id) throw { status: 400, message: 'Missing report id' } satisfies ApiError;
    const res = await request<WireReportResponse>(`/report/${encodeURIComponent(id)}`, { method: 'GET' }, options);
    return res.report;
  },

  /**
   * Export a report. The backend streams the rendered file as raw bytes with a
   * Content-Disposition filename; this reads it into a Blob the UI can download.
   */
  async exportReport(reportId: string, format: ExportFormat, options?: RequestOptions): Promise<ExportResult> {
    if (!reportId) throw { status: 400, message: 'Missing report id' } satisfies ApiError;
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), options?.timeoutMs ?? DEFAULT_TIMEOUT_MS);
    if (options?.signal) {
      if (options.signal.aborted) controller.abort();
      else options.signal.addEventListener('abort', () => controller.abort(), { once: true });
    }
    try {
      const res = await fetch(url('/export/pdf'), {
        ...jsonInit('POST', { report_id: reportId, format }),
        signal: controller.signal,
      });
      if (!res.ok) throw await toApiError(res);
      const fallbackExt = format === 'markdown' ? 'md' : format;
      const filename =
        filenameFromDisposition(res.headers.get('content-disposition')) ||
        `investment-report-${reportId}.${fallbackExt}`;
      const blob = await res.blob();
      return { filename, blob };
    } catch (err) {
      if (err && typeof err === 'object' && 'status' in err) throw err as ApiError;
      if (err instanceof DOMException && err.name === 'AbortError') {
        throw { status: 0, message: 'Export aborted or timed out' } satisfies ApiError;
      }
      throw { status: 0, message: err instanceof Error ? err.message : 'Export failed' } satisfies ApiError;
    } finally {
      clearTimeout(timeout);
    }
  },
};

/** Parse a filename out of a Content-Disposition header, if present. */
function filenameFromDisposition(header: string | null): string | null {
  if (!header) return null;
  const star = /filename\*=(?:UTF-8'')?([^;]+)/i.exec(header);
  if (star?.[1]) {
    try {
      return decodeURIComponent(star[1].replace(/^"|"$/g, '').trim());
    } catch {
      /* fall through to the plain form */
    }
  }
  const plain = /filename="?([^"]+)"?/i.exec(header);
  return plain?.[1]?.trim() ?? null;
}

/** Trigger a browser download for a Blob. */
export function downloadBlob(blob: Blob, filename: string): void {
  const href = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = href;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(href);
}

export function isApiError(err: unknown): err is ApiError {
  return Boolean(err && typeof err === 'object' && 'status' in err && 'message' in err);
}
