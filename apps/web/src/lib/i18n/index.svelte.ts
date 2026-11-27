import { browser } from '$app/environment';
import { ptBR } from './pt-BR';
import { enUS } from './en-US';

export type Locale = 'pt-BR' | 'en-US';

const STORAGE_KEY = 'adv_locale';

class I18nState {
	locale = $state<Locale>('pt-BR');

	constructor() {
		if (browser) {
			try {
				const stored = localStorage.getItem(STORAGE_KEY);
				if (stored === 'en-US' || stored === 'pt-BR') {
					this.locale = stored;
				}
			} catch {
				// Ignore storage access errors
			}
		}
	}

	get dict() {
		return this.locale === 'pt-BR' ? ptBR : enUS;
	}

	status(value: string): string {
		const labels = this.dict.status;
		return Object.hasOwn(labels, value) ? labels[value as keyof typeof labels] : labels.UNKNOWN;
	}

	setLocale(next: Locale) {
		this.locale = next;
		if (browser) {
			try {
				localStorage.setItem(STORAGE_KEY, next);
			} catch {
				// Ignore storage access errors
			}
			document.documentElement.setAttribute('lang', next);
		}
	}

	toggleLocale() {
		this.setLocale(this.locale === 'pt-BR' ? 'en-US' : 'pt-BR');
	}
}

export const i18n = new I18nState();

export function interpolate(template: string, params: Record<string, string | number>): string {
	return template.replace(/\{(\w+)\}/g, (_, key: string) => String(params[key] ?? ''));
}
