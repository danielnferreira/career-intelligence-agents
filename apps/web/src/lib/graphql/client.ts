import { browser } from '$app/environment';
import { env } from '$env/dynamic/public';
import { auth } from '$stores/auth.svelte';

export interface GraphQLErrorItem {
	readonly message: string;
	readonly extensions?: Readonly<Record<string, unknown>>;
}

export interface GraphQLResponse<TData> {
	readonly data?: TData;
	readonly errors?: readonly GraphQLErrorItem[];
}

export interface ApiResult<TData> {
	readonly ok: boolean;
	readonly data: TData | null;
	readonly error: string | null;
	readonly disconnected: boolean;
	readonly correlationId: string;
}

const DEFAULT_ENDPOINT = '/graphql';

export function getGraphQLEndpoint(): string {
	const configured = env.PUBLIC_GRAPHQL_ENDPOINT?.trim();
	return configured && configured.length > 0 ? configured : DEFAULT_ENDPOINT;
}

export function generateCorrelationId(): string {
	const randomPart = Math.random().toString(36).slice(2, 10);
	return `web-${Date.now().toString(36)}-${randomPart}`;
}

/**
 * Typed GraphQL client bound to the single canonical API gateway (`apps/api`).
 * Uses `$env/dynamic/public` for `PUBLIC_GRAPHQL_ENDPOINT` and attaches in-memory
 * Firebase Auth ID tokens automatically when signed in.
 * Never fabricates data when the API is unreachable; returns an honest
 * `disconnected: true` state so the UI displays explicit disconnected/empty feedback.
 */
export async function executeGraphQL<
	TData,
	TVariables extends Record<string, unknown> = Record<string, never>
>(
	query: string,
	variables?: TVariables,
	options?: {
		readonly signal?: AbortSignal;
		readonly authToken?: string | null;
		readonly endpoint?: string;
	}
): Promise<ApiResult<TData>> {
	const correlationId = generateCorrelationId();
	const endpoint = options?.endpoint ?? getGraphQLEndpoint();

	if (!browser && endpoint.startsWith('/')) {
		return {
			ok: false,
			data: null,
			error: 'API_NOT_CONFIGURED_SSR',
			disconnected: true,
			correlationId
		};
	}

	const headers: Record<string, string> = {
		'Content-Type': 'application/json',
		'X-Correlation-Id': correlationId
	};

	const token = options?.authToken !== undefined ? options.authToken : await auth.getFreshToken();
	if (token) {
		headers['Authorization'] = `Bearer ${token}`;
	}

	try {
		const response = await fetch(endpoint, {
			method: 'POST',
			headers,
			body: JSON.stringify({ query, variables: variables ?? {} }),
			signal: options?.signal
		});

		if (!response.ok) {
			return {
				ok: false,
				data: null,
				error: `HTTP_${response.status}`,
				disconnected: response.status === 404 || response.status >= 502,
				correlationId
			};
		}

		const payload = (await response.json()) as GraphQLResponse<TData>;
		if (payload.errors && payload.errors.length > 0) {
			const firstMessage = payload.errors[0]?.message ?? 'GraphQL error';
			return {
				ok: false,
				data: null,
				error: firstMessage,
				disconnected: false,
				correlationId
			};
		}

		if (payload.data === undefined) {
			return {
				ok: false,
				data: null,
				error: 'EMPTY_GRAPHQL_RESPONSE',
				disconnected: false,
				correlationId
			};
		}

		return {
			ok: true,
			data: payload.data,
			error: null,
			disconnected: false,
			correlationId
		};
	} catch (err) {
		const isAbort = err instanceof Error && err.name === 'AbortError';
		return {
			ok: false,
			data: null,
			error: isAbort ? 'REQUEST_CANCELLED' : 'API_UNREACHABLE',
			disconnected: !isAbort,
			correlationId
		};
	}
}
