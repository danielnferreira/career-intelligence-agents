<script lang="ts">
	export type BadgeTone = 'active' | 'closed' | 'unknown' | 'warning' | 'running' | 'evidence';

	interface Props {
		tone: BadgeTone;
		label: string;
		mono?: boolean;
	}

	let { tone, label, mono = false }: Props = $props();

	const toneStyles: Record<BadgeTone, string> = {
		active:
			'background-color: var(--status-active-bg); color: var(--status-active-text); border-color: var(--status-active-border);',
		closed:
			'background-color: var(--status-closed-bg); color: var(--status-closed-text); border-color: var(--status-closed-border);',
		unknown:
			'background-color: var(--status-unknown-bg); color: var(--status-unknown-text); border-color: var(--status-unknown-border);',
		warning:
			'background-color: var(--status-warning-bg); color: var(--status-warning-text); border-color: var(--status-warning-border);',
		running:
			'background-color: var(--status-running-bg); color: var(--status-running-text); border-color: var(--status-running-border);',
		evidence:
			'background-color: var(--evidence-chip-bg); color: var(--evidence-chip-text); border-color: var(--evidence-chip-border);'
	};
</script>

<span
	class="inline-flex items-center gap-1 rounded px-2 py-0.5 text-[11px] font-semibold tracking-wide border whitespace-nowrap {mono
		? 'font-mono-tech'
		: ''}"
	style={toneStyles[tone]}
>
	{label}
</span>
