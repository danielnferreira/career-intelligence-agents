import { describe, expect, it } from 'vitest';
import {
	APPLICATION_STAGES,
	DEFAULT_USER_SETTINGS,
	sanitizeExternalText
} from './contracts-placeholder';
import {
	extractEvidenceTags,
	getOfficialCvFilename,
	requiresManualSubmissionConfirmation,
	toSafeHttpUrl,
	validatePdfBufferClient
} from '../utils/formatters';

describe('contracts-placeholder and domain invariants', () => {
	it('returns exact official CV download filenames without suffixes', () => {
		expect(getOfficialCvFilename('PT')).toBe('CV_Candidate_2026_PT.pdf');
		expect(getOfficialCvFilename('EN')).toBe('CV_Candidate_2026_EN.pdf');
	});

	it('includes rejection and enforces manual confirmation on APPLIED_MANUALLY', () => {
		expect(APPLICATION_STAGES).toContain('REJECTED');
		expect(APPLICATION_STAGES).toContain('APPLIED_MANUALLY');
		expect(requiresManualSubmissionConfirmation('APPLIED_MANUALLY')).toBe(true);
		expect(requiresManualSubmissionConfirmation('READY_TO_APPLY')).toBe(false);
		expect(requiresManualSubmissionConfirmation('SHORTLISTED')).toBe(false);
	});

	it('sanitizes untrusted external job description HTML and scripts', () => {
		const raw =
			'<h1>Senior TPM</h1><script>alert("xss")</script><style>body{display:none}</style><p>Lead <b>AI</b> programs.</p>';
		const clean = sanitizeExternalText(raw);
		expect(clean).not.toContain('<script>');
		expect(clean).not.toContain('alert');
		expect(clean).not.toContain('<style>');
		expect(clean).not.toContain('<h1>');
		expect(clean).toContain('Senior TPM');
		expect(clean).toContain('Lead AI programs.');
	});

	it('extracts deduplicated [EV-xxx] and [EVID-xxx] evidence tags', () => {
		const tags = extractEvidenceTags('Led delivery [EV-001] and governance [EV-014] [EV-001] [EVID-022].');
		expect(tags).toEqual(['EV-001', 'EV-014', 'EVID-022']);
	});

	it('sets required Brazil/Niterói/LinkedIn-excluded defaults', () => {
		expect(DEFAULT_USER_SETTINGS.regions).toContain('Brasil');
		expect(DEFAULT_USER_SETTINGS.workModes).toEqual(['REMOTE', 'HYBRID']);
		expect(DEFAULT_USER_SETTINGS.hybridCity).toBe('Niterói - RJ');
		expect(DEFAULT_USER_SETTINGS.scheduleTime).toBe('09:00');
		expect(DEFAULT_USER_SETTINGS.timezone).toBe('America/Sao_Paulo');
		expect(DEFAULT_USER_SETTINGS.minFitScore).toBe(80);
		expect(DEFAULT_USER_SETTINGS.autoDraftOptIn).toBe(false);
		expect(DEFAULT_USER_SETTINGS.excludedSources).toContain('LinkedIn');
	});

	it('blocks non-http(s) external URLs such as javascript: and data:', () => {
		expect(toSafeHttpUrl('https://boards.greenhouse.io/acme/jobs/123')).toBe(
			'https://boards.greenhouse.io/acme/jobs/123'
		);
		expect(toSafeHttpUrl('javascript:alert(1)')).toBeNull();
		expect(toSafeHttpUrl('data:text/html,<script>alert(1)</script>')).toBeNull();
		expect(toSafeHttpUrl('')).toBeNull();
	});

	it('validates client-side PDF magic bytes, extension, and size limits', () => {
		const validPdf = new Uint8Array([0x25, 0x50, 0x44, 0x46, 0x2d, 0x31, 0x2e, 0x37]);
		expect(validatePdfBufferClient('base.pdf', validPdf)).toEqual({ valid: true });
		expect(validatePdfBufferClient('base.txt', validPdf)).toEqual({
			valid: false,
			reason: 'INVALID_EXTENSION'
		});
		expect(validatePdfBufferClient('fake.pdf', new Uint8Array([0x48, 0x54, 0x4d, 0x4c]))).toEqual({
			valid: false,
			reason: 'INVALID_MAGIC_BYTES'
		});
		expect(validatePdfBufferClient('empty.pdf', new Uint8Array([]))).toEqual({
			valid: false,
			reason: 'INVALID_SIZE'
		});
	});
});
