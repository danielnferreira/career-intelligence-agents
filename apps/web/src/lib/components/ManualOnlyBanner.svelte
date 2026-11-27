<script lang="ts">
	import { ShieldCheck } from 'lucide-svelte';
	import { i18n } from '$i18n/index.svelte';
</script>

<div
	class="flex items-center gap-2 rounded-lg border px-3 py-2 text-[12px]"
	style="background-color: var(--accent-soft); color: var(--text-primary); border-color: var(--border-subtle);"
>
	<ShieldCheck size={15} strokeWidth={1.5} class="shrink-0" style="color: var(--accent-primary);" />
	<span>{i18n.dict.app.manualOnlyNotice}</span>
</div>
