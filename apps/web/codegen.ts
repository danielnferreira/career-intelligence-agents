import type { CodegenConfig } from '@graphql-codegen/cli';

/**
 * GraphQL Codegen configuration bound to Codex's canonical schema in `packages/contracts/`.
 * Run `pnpm codegen` once `packages/contracts/graphql/schema.graphql` is published by Codex,
 * then swap imports from `$graphql/contracts-placeholder` to `$graphql/generated/graphql`.
 */
const config: CodegenConfig = {
	schema: '../../packages/contracts/schema.graphql',
	documents: ['src/lib/graphql/operations/**/*.graphql', 'src/**/*.{ts,svelte}'],
	ignoreNoDocuments: false,
	generates: {
		'./src/lib/graphql/generated/graphql.ts': {
			plugins: ['typescript', 'typescript-operations'],
			config: {
				strictScalars: true,
				enumsAsTypes: true,
				useTypeImports: true,
				avoidOptionals: { field: true, inputValue: false },
				scalars: {
					DateTime: 'string',
					JSON: '{ [key: string]: unknown }',
					UUID: 'string'
				}
			}
		}
	}
};

export default config;
