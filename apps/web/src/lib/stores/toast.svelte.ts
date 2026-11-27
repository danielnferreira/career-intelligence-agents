export type ToastVariant = 'success' | 'error' | 'info';

export interface ToastItem {
	readonly id: string;
	readonly message: string;
	readonly variant: ToastVariant;
	readonly href?: string;
	readonly linkLabel?: string;
}

class ToastStore {
	items = $state<ToastItem[]>([]);

	push(message: string, variant: ToastVariant = 'info', options?: { href?: string; linkLabel?: string }) {
		const id = `toast-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`;
		const next: ToastItem = {
			id,
			message,
			variant,
			href: options?.href,
			linkLabel: options?.linkLabel
		};
		this.items = [...this.items, next];

		if (typeof setTimeout !== 'undefined') {
			setTimeout(() => {
				this.dismiss(id);
			}, 5000);
		}
	}

	dismiss(id: string) {
		this.items = this.items.filter((item) => item.id !== id);
	}
}

export const toast = new ToastStore();
