/**
 * In-memory authentication token store.
 * SECURITY INVARIANT: Firebase Auth ID tokens MUST remain in memory only
 * (NEVER persisted to localStorage or sessionStorage).
 */

type TokenRefreshProvider = () => Promise<string | null>;

class AuthState {
	private token = $state<string | null>(null);
	private email = $state<string | null>(null);
	private refreshProvider: TokenRefreshProvider | null = null;

	get isAuthenticated(): boolean {
		return this.token !== null;
	}

	get userEmail(): string | null {
		return this.email;
	}

	setToken(nextToken: string | null, nextEmail?: string | null) {
		this.token = nextToken;
		if (nextEmail !== undefined) {
			this.email = nextEmail;
		} else if (nextToken === null) {
			this.email = null;
		}
	}

	registerRefreshProvider(provider: TokenRefreshProvider | null) {
		this.refreshProvider = provider;
	}

	async getFreshToken(): Promise<string | null> {
		if (this.refreshProvider) {
			try {
				this.token = await this.refreshProvider();
			} catch {
				this.token = null;
			}
		}
		return this.token;
	}

	clear() {
		this.token = null;
		this.email = null;
	}
}

export const auth = new AuthState();
