import { getGraphQLEndpoint } from './client';
import { auth } from '$stores/auth.svelte';

/** All private HTTP requests use the same API origin and identity as GraphQL. */
export async function apiFetch(path: string, init: RequestInit = {}): Promise<Response> {
  const token = await auth.getFreshToken();
  if (!token) throw new Error('AUTH_REQUIRED');
  const endpoint = new URL(getGraphQLEndpoint(), window.location.origin);
  const headers = new Headers(init.headers);
  headers.set('Authorization', `Bearer ${token}`);
  const response = await fetch(new URL(path, endpoint), { ...init, headers });
  if (!response.ok) {
    let detail = `HTTP_${response.status}`;
    try {
      const body = await response.json();
      if (typeof body?.detail === 'string' && body.detail) detail = body.detail;
      else if (typeof body?.message === 'string' && body.message) detail = body.message;
    } catch {
      // Non-JSON error body; keep status code.
    }
    throw new Error(detail);
  }
  return response;
}

export async function uploadBaseCv(file: File, language: 'PT' | 'EN') {
  return (await apiFetch(`/v1/templates/${language}`, {
    method: 'POST', body: file, headers: { 'Content-Type': 'application/pdf' }
  })).json();
}

export async function openResume(id: string, filename: string, preview = false) {
  if (!preview) {
    const response = await apiFetch(`/v1/resumes/${encodeURIComponent(id)}/download-url`, { method: 'POST' });
    const signed: {url: string} = await response.json();
    const link = document.createElement('a'); link.href = signed.url; link.download = filename; link.rel = 'noopener'; link.click();
    return;
  }
  const response = await apiFetch(`/v1/resumes/${encodeURIComponent(id)}/${preview ? 'preview' : 'download'}`);
  const url = URL.createObjectURL(await response.blob());
  const link = document.createElement('a');
  link.href = url;
  if (preview) { link.target = '_blank'; link.rel = 'noopener'; }
  else link.download = filename;
  link.click();
  // Leave time for the browser PDF viewer to open the object URL.
  setTimeout(() => URL.revokeObjectURL(url), 60_000);
}
