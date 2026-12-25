<script>
	import AssetManager_Dashboard from './asset-manager/dashboard.svelte';
	import ScheduleManager_Dashboard from './schedule-manager/dashboard.svelte';
	import { device } from '$lib/stores/device';
	import '$lib/styles/module.css';
	import '$lib/styles/module-common.css';
	import ModuleIcon from '$lib/components/ui/ModuleIcon.svelte';
	import QuoteOfTheDay from '$lib/components/ui/QuoteOfTheDay.svelte';

	const modules = [
		{ name: 'Asset Manager', href: '/asset-manager', icon: 'asset' },
		{ name: 'Schedule', href: '/schedule-manager', icon: 'schedule' },
		{ name: 'Notebook', href: '/notebook', icon: 'notebook' },
		{ name: 'Projects', href: '/projects', icon: 'projects' },
		{ name: 'Drive', href: '/drive', icon: 'drive' },
		{ name: 'Invest', href: '/invest', icon: 'invest' },
		{ name: 'Slides', href: '/slides/', icon: 'slides' }
	];
	const hiddenModules = [
		{ name: 'Chat', href: '/chat', icon: 'chat' },
		{ name: 'System Test', href: '/test', icon: 'test' }
	];
	let expanded = $state(false);
</script>

<svelte:head>
	<title>홈 - Home Server</title>
</svelte:head>

<div class="home-page" class:mobile={$device.isMobile} class:tablet={$device.isTablet}>
	<nav class="module-nav">
		{#each modules as mod}
			<a href={mod.href} class="module-btn" data-sveltekit-reload>
				<span class="module-icon"><ModuleIcon name={mod.icon} /></span>
				<span class="module-name">{mod.name}</span>
			</a>
		{/each}
	</nav>
	<button class="more-toggle" class:open={expanded} onclick={() => (expanded = !expanded)} aria-expanded={expanded}>
		{expanded ? '접기 ▲' : '더보기 ▼'}
	</button>
	{#if expanded}
		<nav class="module-nav hidden-nav">
			{#each hiddenModules as mod}
				<a href={mod.href} class="module-btn" data-sveltekit-reload>
					<span class="module-icon"><ModuleIcon name={mod.icon} /></span>
					<span class="module-name">{mod.name}</span>
				</a>
			{/each}
		</nav>
	{/if}

	<QuoteOfTheDay />

	<div class="dashboard-container">
		<!-- Asset Manager Dashboard -->
		<AssetManager_Dashboard />
	</div>

	<div class="dashboard-container">
		<!-- Schedule Manager Dashboard -->
		<ScheduleManager_Dashboard />
	</div>
</div>

<style>
	.home-page {
		max-width: 1200px;
		margin: 0 auto;
		padding: 20px;
	}

	.module-nav {
		display: grid;
		grid-template-columns: repeat(auto-fill, minmax(120px, 140px));
		justify-content: start;
		gap: 12px;
	}

	.more-toggle {
		display: block;
		margin: 8px 0 40px;
		padding: 6px 0;
		text-align: left;
		background: none;
		border: none;
		color: var(--text-tertiary);
		font: inherit;
		font-size: 13px;
		cursor: pointer;
	}

	.more-toggle.open {
		margin-bottom: 8px;
	}

	.hidden-nav {
		margin-bottom: 40px;
	}

	.more-toggle:hover {
		color: var(--text-secondary);
	}

	.module-btn {
		display: flex;
		flex-direction: column;
		align-items: center;
		justify-content: center;
		gap: 8px;
		padding: 20px 12px;
		border-radius: var(--radius-md);
		border: 1px solid transparent;
		background: var(--bg-primary-dark);
		text-decoration: none;
		color: var(--text-primary);

		transition: background 0.15s, border-color 0.15s, transform 0.1s;
		cursor: pointer;
		font: inherit;
	}

	.module-btn:hover {
		background: var(--bg-primary);
		border: 1px solid var(--border-color-dark);
		transform: translateY(-2px);
	}

	.module-icon {
		display: flex;
		color: var(--text-tertiary);
	}

	.module-btn:hover .module-icon {
		color: var(--text-secondary);
	}

	.module-name {
		font-size: 15px;
		font-weight: 600;
		letter-spacing: 0.02em;
	}

	.dashboard-container {
		margin-bottom: 48px;
	}

	/* Tablet/Mobile (< 768px) */
	.home-page {
		&.tablet {
			padding: 8px;

			.module-nav {
				gap: 8px;
			}

			.more-toggle:not(.open) {
				margin-bottom: 28px;
			}

			.hidden-nav {
				margin-bottom: 28px;
			}

			.dashboard-container {
				margin-bottom: 36px;
			}
		}

		/* Mobile (< 320px) */
		&.mobile {
			padding: 4px;

			.module-nav {
				gap: 6px;
			}

			.module-btn {
				padding: 14px 8px;
			}

			.module-icon {
				font-size: 22px;
			}
		}
	}
</style>
