import type { ApplicationStage, DocumentLanguage, SalaryRange } from '$graphql/contracts-placeholder';
import type { Locale } from '$i18n/index.svelte';

export const OFFICIAL_CV_FILENAMES = {
	PT: 'CV_Candidate_2026_PT.pdf',
	EN: 'CV_Candidate_2026_EN.pdf'
} as const;

export function getOfficialCvFilename(
	language: DocumentLanguage
): 'CV_Candidate_2026_PT.pdf' | 'CV_Candidate_2026_EN.pdf' {
	return OFFICIAL_CV_FILENAMES[language];
}

/**
 * Formats compensation strictly without fabricating values.
 * Missing or undisclosed salary ALWAYS renders "Não informada" (PT-BR) or "Not disclosed" (EN-US).
 */
export function formatSalary(salary: SalaryRange | null | undefined, locale: Locale): string {
	const fallback = locale === 'pt-BR' ? 'Não informada' : 'Not disclosed';
	if (!salary || !salary.disclosed || (salary.min === null && salary.max === null)) {
		return fallback;
	}

	const currency = salary.currency ?? (locale === 'pt-BR' ? 'BRL' : 'USD');
	const fmt = new Intl.NumberFormat(locale, {
		style: 'currency',
		currency,
		maximumFractionDigits: 0
	});

	const periodSuffix =
		salary.period === 'MONTHLY'
			? locale === 'pt-BR'
				? '/mês'
				: '/mo'
			: salary.period === 'YEARLY'
				? locale === 'pt-BR'
					? '/ano'
					: '/yr'
				: salary.period === 'HOURLY'
					? locale === 'pt-BR'
						? '/h'
						: '/hr'
					: '';

	if (salary.min !== null && salary.max !== null) {
		return `${fmt.format(salary.min)} – ${fmt.format(salary.max)}${periodSuffix}`;
	}
	if (salary.min !== null) {
		return `${fmt.format(salary.min)}+${periodSuffix}`;
	}
	if (salary.max !== null) {
		const upTo = locale === 'pt-BR' ? 'Até ' : 'Up to ';
		return `${upTo}${fmt.format(salary.max)}${periodSuffix}`;
	}
	return fallback;
}

export function formatDateTime(iso: string | null | undefined, locale: Locale): string {
	if (!iso) return locale === 'pt-BR' ? '—' : '—';
	const date = new Date(iso);
	if (Number.isNaN(date.getTime())) return '—';
	return new Intl.DateTimeFormat(locale, {
		dateStyle: 'short',
		timeStyle: 'short'
	}).format(date);
}

export function formatUsd(amount: number | null): string {
	if (amount === null) return '—';
	return new Intl.NumberFormat('en-US', {
		style: 'currency',
		currency: 'USD',
		minimumFractionDigits: 4,
		maximumFractionDigits: 4
	}).format(amount);
}

export function formatNumber(value: number, locale: Locale): string {
	return new Intl.NumberFormat(locale).format(value);
}

/**
 * Enforces the ZERO auto-apply invariant: moving to APPLIED_MANUALLY
 * always requires an explicit user confirmation modal.
 */
export function requiresManualSubmissionConfirmation(targetStage: ApplicationStage): boolean {
	return targetStage === 'APPLIED_MANUALLY';
}

/**
 * Computes SHA-256 hex digest of a browser File / ArrayBuffer for immutable base CV verification.
 */
export async function computeSha256Hex(buffer: ArrayBuffer): Promise<string> {
	const digest = await crypto.subtle.digest('SHA-256', buffer);
	return Array.from(new Uint8Array(digest))
		.map((b) => b.toString(16).padStart(2, '0'))
		.join('');
}

/**
 * Extracts `[EV-xxx]` or `[EVID-xxx]` evidence tags from adapted CV text.
 */
export function extractEvidenceTags(text: string): string[] {
	const matches = text.match(/\[EV(?:ID)?-\d{2,4}\]/g);
	if (!matches) return [];
	return Array.from(new Set(matches.map((m) => m.slice(1, -1))));
}

/**
 * Validates external URLs strictly as http(s) to prevent `javascript:` / `data:` href injection.
 */
export function toSafeHttpUrl(rawUrl: string | null | undefined): string | null {
	if (!rawUrl) return null;
	try {
		const parsed = new URL(rawUrl.trim());
		if (parsed.protocol === 'https:' || parsed.protocol === 'http:') {
			return parsed.toString();
		}
		return null;
	} catch {
		return null;
	}
}

export const MAX_BASE_CV_BYTES = 15 * 1024 * 1024; // 15 MB client-side guard (server enforces authoritative check)

/**
 * Client-side PDF pre-validation: checks filename extension, max byte size, and `%PDF-` magic header.
 */
export function validatePdfBufferClient(
	filename: string,
	bytes: Uint8Array
): { valid: true } | { valid: false; reason: string } {
	if (!filename.toLowerCase().endsWith('.pdf')) {
		return { valid: false, reason: 'INVALID_EXTENSION' };
	}
	if (bytes.byteLength === 0 || bytes.byteLength > MAX_BASE_CV_BYTES) {
		return { valid: false, reason: 'INVALID_SIZE' };
	}
	const hasPdfMagic =
		bytes.byteLength >= 5 &&
		bytes[0] === 0x25 && // %
		bytes[1] === 0x50 && // P
		bytes[2] === 0x44 && // D
		bytes[3] === 0x46 && // F
		bytes[4] === 0x2d; // -
	if (!hasPdfMagic) {
		return { valid: false, reason: 'INVALID_MAGIC_BYTES' };
	}
	return { valid: true };
}
