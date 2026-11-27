<script lang="ts">
	import '../app.css';
	import type { Snippet } from 'svelte';
	import { page } from '$app/state';
	import { goto } from '$app/navigation';
	import {
		LayoutDashboard,
		Briefcase,
		Kanban,
		UserCheck,
		FileDiff,
		FolderArchive,
		Cpu,
		BarChart3,
		Coins,
		Settings,
		LogIn,
		Sun,
		Moon,
		Languages,
		PanelLeftClose,
		PanelLeftOpen,
		Menu,
		Search,
		X
	} from 'lucide-svelte';
	import { onMount } from 'svelte';
	import { i18n } from '$i18n/index.svelte';
	import { theme } from '$stores/theme.svelte';
	import { auth } from '$stores/auth.svelte';
	import { agentsStatus } from '$stores/agents.svelte';
	import { toast } from '$stores/toast.svelte';
	import { executeGraphQL } from '$graphql/client';
	import { AGENT_RUNS_QUERY } from '$graphql/queries';
	import type { AgentRunRecord } from '$graphql/contracts-placeholder';
	import { restoreAuthSession, signInGoogle, signOutGoogle } from '$lib/auth/firebase';
	import ToastHost from '$components/ToastHost.svelte';
	import Modal from '$components/Modal.svelte';

	let signingIn = $state(false);

	async function syncAgentStatus() {
		if (!auth.isAuthenticated) {
			agentsStatus.setActive(0);
			return;
		}
		const res = await executeGraphQL<{ agentRuns: AgentRunRecord[] }>(AGENT_RUNS_QUERY);
		if (res.ok && res.data) {
			const live = res.data.agentRuns.filter(
				(r) => r.status === 'PENDING' || r.status === 'RUNNING'
			).length;
			agentsStatus.setActive(live);
		}
	}

	onMount(() => {
		void restoreAuthSession().then(() => syncAgentStatus());
	});

	async function handleTopbarSignIn() {
		signingIn = true;
		try {
			await signInGoogle();
		} catch (cause) {
			toast.push(cause instanceof Error ? cause.message : 'AUTH_FAILED', 'error');
		} finally {
			signingIn = false;
		}
	}

	interface Props {
		children: Snippet;
	}

	let { children }: Props = $props();

	let sidebarCollapsed = $state(false);
	let mobileMenuOpen = $state(false);
	let commandOpen = $state(false);
	let commandQuery = $state('');

	interface NavItem {
		readonly href: string;
		readonly labelKey: keyof typeof i18n.dict.nav;
		readonly icon: typeof LayoutDashboard;
	}

	interface NavGroup {
		readonly titleKey: keyof typeof i18n.dict.nav;
		readonly items: readonly NavItem[];
	}

	const navGroups: readonly NavGroup[] = [
		{
			titleKey: 'groupCore',
			items: [
				{ href: '/', labelKey: 'dashboard', icon: LayoutDashboard },
				{ href: '/opportunities', labelKey: 'opportunities', icon: Briefcase },
				{ href: '/kanban', labelKey: 'kanban', icon: Kanban }
			]
		},
		{
			titleKey: 'groupResume',
			items: [
				{ href: '/profile', labelKey: 'profile', icon: UserCheck },
				{ href: '/cv-studio', labelKey: 'cvStudio', icon: FileDiff },
				{ href: '/resumes', labelKey: 'resumes', icon: FolderArchive }
			]
		},
		{
			titleKey: 'groupIntelligence',
			items: [
				{ href: '/agents', labelKey: 'agents', icon: Cpu },
				{ href: '/market', labelKey: 'market', icon: BarChart3 },
				{ href: '/ai-usage', labelKey: 'aiUsage', icon: Coins }
			]
		},
		{
			titleKey: 'groupSystem',
			items: [
				{ href: '/settings', labelKey: 'settings', icon: Settings },
				{ href: '/onboarding', labelKey: 'onboarding', icon: LogIn }
			]
		}
	];

	const flatNavItems = navGroups.flatMap((g) => g.items);

	const filteredCommands = $derived(
		flatNavItems.filter((item) => {
			const label = i18n.dict.nav[item.labelKey].toLowerCase();
			return label.includes(commandQuery.trim().toLowerCase());
		})
	);

	const currentTitle = $derived.by(() => {
		const path = page.url.pathname;
		if (path.startsWith('/opportunities/')) return i18n.dict.nav.opportunities;
		const match = flatNavItems.find((item) =>
			item.href === '/' ? path === '/' : path.startsWith(item.href)
		);
		return match ? i18n.dict.nav[match.labelKey] : i18n.dict.app.name;
	});

	function isActive(href: string): boolean {
		const path = page.url.pathname;
		if (href === '/') return path === '/';
		return path === href || path.startsWith(`${href}/`);
	}

	function handleGlobalKeydown(event: KeyboardEvent) {
		if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') {
			event.preventDefault();
			commandOpen = !commandOpen;
			commandQuery = '';
		}
	}

	function navigateCommand(href: string) {
		commandOpen = false;
		commandQuery = '';
		mobileMenuOpen = false;
		goto(href);
	}
</script>

<svelte:window onkeydown={handleGlobalKeydown} />

<a href="#main-content" class="skip-link">{i18n.dict.app.skipToContent}</a>

<div
	class="grid h-[100dvh] w-full overflow-hidden"
	style="grid-template-columns: {sidebarCollapsed ? '64px' : '240px'} minmax(0, 1fr);"
>
	<!-- Desktop Sidebar -->
	<aside
		aria-label="Primary navigation"
		class="hidden lg:flex flex-col border-r overflow-y-auto overflow-x-hidden"
		style="background-color: var(--bg-surface); border-color: var(--border-subtle);"
	>
		<div
			class="flex h-[56px] shrink-0 items-center justify-between px-3 border-b"
			style="border-color: var(--border-subtle);"
		>
			{#if !sidebarCollapsed}
				<a
					href="/"
					class="flex items-center gap-2 font-semibold text-[14px] tracking-tight no-underline truncate"
					style="color: var(--text-primary);"
				>
					<span
						class="flex h-7 w-7 shrink-0 items-center justify-center rounded-md text-[12px] font-bold"
						style="background-color: var(--accent-primary); color: var(--accent-text-on-fill);"
					>
						AV
					</span>
					<span class="truncate">{i18n.dict.app.name}</span>
				</a>
			{/if}
			<button
				type="button"
				onclick={() => (sidebarCollapsed = !sidebarCollapsed)}
				class="btn-secondary p-1.5 border-0"
				aria-label={sidebarCollapsed
					? i18n.dict.nav.expandSidebar
					: i18n.dict.nav.collapseSidebar}
			>
				{#if sidebarCollapsed}
					<PanelLeftOpen size={16} strokeWidth={1.5} />
				{:else}
					<PanelLeftClose size={16} strokeWidth={1.5} />
				{/if}
			</button>
		</div>

		<nav class="flex-1 px-2 py-3 flex flex-col gap-4">
			{#each navGroups as group (group.titleKey)}
				<div class="flex flex-col gap-1">
					{#if !sidebarCollapsed}
						<p
							class="px-2.5 text-[11px] font-semibold uppercase tracking-wider"
							style="color: var(--text-muted);"
						>
							{i18n.dict.nav[group.titleKey]}
						</p>
					{/if}
					{#each group.items as item (item.href)}
						{@const active = isActive(item.href)}
						{@const Icon = item.icon}
						<a
							href={item.href}
							aria-current={active ? 'page' : undefined}
							title={sidebarCollapsed ? i18n.dict.nav[item.labelKey] : undefined}
							class="flex items-center gap-2.5 rounded-md px-2.5 py-2 text-[13px] font-medium no-underline transition-colors"
							style={active
								? 'background-color: var(--accent-soft); color: var(--accent-link);'
								: 'color: var(--text-secondary);'}
						>
							<Icon size={18} strokeWidth={1.5} class="shrink-0" aria-hidden="true" />
							{#if !sidebarCollapsed}
								<span class="truncate">{i18n.dict.nav[item.labelKey]}</span>
							{/if}
						</a>
					{/each}
				</div>
			{/each}
		</nav>
	</aside>

	<!-- Main Column -->
	<div class="col-span-2 lg:col-span-1 flex flex-col min-w-0 h-[100dvh] overflow-hidden">
		<!-- Sticky Topbar (56px) -->
		<header
			class="flex h-[56px] shrink-0 items-center justify-between gap-3 px-4 lg:px-6 border-b"
			style="background-color: var(--bg-surface); border-color: var(--border-subtle);"
		>
			<div class="flex items-center gap-3 min-w-0">
				<button
					type="button"
					class="btn-secondary p-1.5 lg:hidden"
					onclick={() => (mobileMenuOpen = true)}
					aria-label={i18n.dict.nav.openMenu}
				>
					<Menu size={18} strokeWidth={1.5} />
				</button>
				<h1 class="text-[15px] font-semibold truncate" style="color: var(--text-primary);">
					{currentTitle}
				</h1>
			</div>

			<div class="flex items-center gap-2 shrink-0">
				<button
					type="button"
					onclick={() => {
						commandOpen = true;
						commandQuery = '';
					}}
					class="btn-secondary hidden sm:inline-flex text-[12px] py-1.5 px-2.5"
					style="color: var(--text-muted);"
				>
					<Search size={14} strokeWidth={1.5} aria-hidden="true" />
					<span>{i18n.dict.app.searchPlaceholder}</span>
				</button>

				<a
					href="/agents"
					class="hidden md:inline-flex items-center gap-1.5 rounded px-2 py-1 text-[11px] font-medium border no-underline"
					style={agentsStatus.activeCount > 0
						? 'background-color: var(--accent-soft); color: var(--accent-link); border-color: var(--accent-primary);'
						: 'background-color: var(--status-unknown-bg); color: var(--status-unknown-text); border-color: var(--status-unknown-border);'}
				>
					<span
						class="h-1.5 w-1.5 rounded-full {agentsStatus.activeCount > 0 ? 'animate-pulse' : ''}"
						style="background-color: {agentsStatus.activeCount > 0
							? 'var(--accent-primary)'
							: 'var(--text-muted)'};"
						aria-hidden="true"
					></span>
					{agentsStatus.activeCount > 0
						? `${i18n.dict.topbar.agentRunning} (${agentsStatus.activeCount})`
						: i18n.dict.topbar.agentIdle}
				</a>

				<button
					type="button"
					onclick={() => i18n.toggleLocale()}
					class="btn-secondary py-1.5 px-2.5 text-[12px] font-mono-tech"
					aria-label={i18n.dict.topbar.switchLanguage}
				>
					<Languages size={14} strokeWidth={1.5} aria-hidden="true" />
					<span>{i18n.locale === 'pt-BR' ? 'PT-BR' : 'EN'}</span>
				</button>

				{#if auth.isAuthenticated}
					<button
						type="button"
						onclick={() => void signOutGoogle()}
						class="btn-secondary py-1.5 px-2.5 text-[12px]"
						title={auth.userEmail ?? ''}
					>
						<span class="hidden md:inline max-w-[140px] truncate">{auth.userEmail ?? 'Conta'}</span>
						<span>{i18n.dict.onboarding.signOut}</span>
					</button>
				{:else}
					<button
						type="button"
						disabled={signingIn}
						onclick={handleTopbarSignIn}
						class="btn-primary py-1.5 px-3 text-[12px]"
					>
						<LogIn size={14} strokeWidth={1.5} aria-hidden="true" />
						<span>{i18n.locale === 'pt-BR' ? 'Entrar com Google' : 'Sign in with Google'}</span>
					</button>
				{/if}

				<button
					type="button"
					onclick={() => theme.toggleLightDark()}
					class="btn-secondary p-1.5"
					aria-label={theme.resolved === 'dark'
						? i18n.dict.topbar.themeLight
						: i18n.dict.topbar.themeDark}
				>
					{#if theme.resolved === 'dark'}
						<Sun size={16} strokeWidth={1.5} />
					{:else}
						<Moon size={16} strokeWidth={1.5} />
					{/if}
				</button>
			</div>
		</header>

		<!-- Main Content Area -->
		<main
			id="main-content"
			tabindex="-1"
			class="flex-1 min-w-0 overflow-y-auto overflow-x-hidden px-4 py-5 lg:px-6"
		>
			<div class="mx-auto w-full max-w-[1600px]">
				{@render children()}
			</div>
		</main>
	</div>
</div>

<!-- Mobile Drawer Navigation -->
{#if mobileMenuOpen}
	<div
		class="fixed inset-0 z-50 lg:hidden flex"
		style="background-color: rgb(15 23 42 / 0.55);"
		role="presentation"
		onclick={(e) => {
			if (e.target === e.currentTarget) mobileMenuOpen = false;
		}}
	>
		<aside
			aria-label="Mobile navigation"
			class="w-72 max-w-[85vw] h-full flex flex-col border-r overflow-y-auto"
			style="background-color: var(--bg-surface); border-color: var(--border-subtle);"
		>
			<div
				class="flex h-[56px] items-center justify-between px-4 border-b"
				style="border-color: var(--border-subtle);"
			>
				<span class="font-semibold text-[14px]" style="color: var(--text-primary);">
					{i18n.dict.app.name}
				</span>
				<button
					type="button"
					class="btn-secondary p-1.5"
					onclick={() => (mobileMenuOpen = false)}
					aria-label={i18n.dict.app.close}
				>
					<X size={16} strokeWidth={1.5} />
				</button>
			</div>
			<nav class="p-3 flex flex-col gap-4">
				{#each navGroups as group (group.titleKey)}
					<div class="flex flex-col gap-1">
						<p
							class="px-2 text-[11px] font-semibold uppercase tracking-wider"
							style="color: var(--text-muted);"
						>
							{i18n.dict.nav[group.titleKey]}
						</p>
						{#each group.items as item (item.href)}
							{@const active = isActive(item.href)}
							{@const Icon = item.icon}
							<a
								href={item.href}
								onclick={() => (mobileMenuOpen = false)}
								aria-current={active ? 'page' : undefined}
								class="flex items-center gap-2.5 rounded-md px-2.5 py-2 text-[13px] font-medium no-underline"
								style={active
									? 'background-color: var(--accent-soft); color: var(--accent-link);'
									: 'color: var(--text-secondary);'}
							>
								<Icon size={18} strokeWidth={1.5} aria-hidden="true" />
								<span>{i18n.dict.nav[item.labelKey]}</span>
							</a>
						{/each}
					</div>
				{/each}
			</nav>
		</aside>
	</div>
{/if}

<!-- Quick Command Palette (Ctrl+K) -->
<Modal
	open={commandOpen}
	title={i18n.dict.app.searchPlaceholder}
	onClose={() => (commandOpen = false)}
>
	<div class="flex flex-col gap-3">
		<input
			type="search"
			class="input-field"
			bind:value={commandQuery}
			placeholder={i18n.dict.opportunities.searchPlaceholder}
		/>
		<ul class="flex flex-col gap-1 list-none p-0 m-0">
			{#each filteredCommands as item (item.href)}
				{@const Icon = item.icon}
				<li>
					<button
						type="button"
						onclick={() => navigateCommand(item.href)}
						class="w-full flex items-center gap-2.5 rounded-md px-3 py-2 text-left text-[13px] bg-transparent border-0 cursor-pointer hover:opacity-90"
						style="color: var(--text-primary);"
					>
						<Icon size={16} strokeWidth={1.5} style="color: var(--text-muted);" />
						<span>{i18n.dict.nav[item.labelKey]}</span>
						<span class="ml-auto font-mono-tech text-[11px]" style="color: var(--text-muted);">
							{item.href}
						</span>
					</button>
				</li>
			{/each}
		</ul>
	</div>
</Modal>

<ToastHost />
