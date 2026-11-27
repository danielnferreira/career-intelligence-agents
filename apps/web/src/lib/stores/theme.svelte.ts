import { browser } from '$app/environment';

export type ThemePreference = 'light' | 'dark' | 'system';
export type ResolvedTheme = 'light' | 'dark';

const STORAGE_KEY = 'adv_theme';

class ThemeState {
	preference = $state<ThemePreference>('system');
	resolved = $state<ResolvedTheme>('light');

	constructor() {
		if (browser) {
			try {
				const stored = localStorage.getItem(STORAGE_KEY);
				if (stored === 'light' || stored === 'dark' || stored === 'system') {
					this.preference = stored;
				}
			} catch {
				// Ignore storage errors
			}
			this.syncResolved();
		}
	}

	syncResolved() {
		if (!browser) return;
		const prefersDark = window.matchMedia('(prefers-color-scheme: dark)').matches;
		const next: ResolvedTheme =
			this.preference === 'system' ? (prefersDark ? 'dark' : 'light') : this.preference;
		this.resolved = next;
		document.documentElement.setAttribute('data-theme', next);
	}

	setPreference(next: ThemePreference) {
		this.preference = next;
		if (browser) {
			try {
				localStorage.setItem(STORAGE_KEY, next);
			} catch {
				// Ignore storage errors
			}
			this.syncResolved();
		}
	}

	toggleLightDark() {
		this.setPreference(this.resolved === 'dark' ? 'light' : 'dark');
	}
}

export const theme = new ThemeState();
