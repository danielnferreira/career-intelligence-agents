import { describe, expect, it } from 'vitest';
import { ptBR } from './pt-BR';
import { enUS } from './en-US';
import { formatSalary, formatUsd } from '../utils/formatters';

function collectKeys(obj: Record<string, unknown>, prefix = ''): string[] {
	const keys: string[] = [];
	for (const [k, v] of Object.entries(obj)) {
		const path = prefix ? `${prefix}.${k}` : k;
		if (v && typeof v === 'object' && !Array.isArray(v)) {
			keys.push(...collectKeys(v as Record<string, unknown>, path));
		} else {
			keys.push(path);
		}
	}
	return keys.sort();
}

describe('i18n parity and formatters', () => {
	it('maintains 100% key parity between pt-BR and en-US dictionaries', () => {
		const ptKeys = collectKeys(ptBR as unknown as Record<string, unknown>);
		const enKeys = collectKeys(enUS as unknown as Record<string, unknown>);
		expect(enKeys).toEqual(ptKeys);
		expect(ptKeys.length).toBeGreaterThan(100);
	});

	it('never fabricates $0 for missing or undisclosed salary in either locale', () => {
		expect(formatSalary(null, 'pt-BR')).toBe('Não informada');
		expect(formatSalary(null, 'en-US')).toBe('Not disclosed');
		expect(
			formatSalary(
				{ min: null, max: null, currency: 'BRL', period: 'MONTHLY', disclosed: false },
				'pt-BR'
			)
		).toBe('Não informada');
	});

	it('formats disclosed salary ranges and USD costs accurately', () => {
		const brRange = formatSalary(
			{ min: 25000, max: 32000, currency: 'BRL', period: 'MONTHLY', disclosed: true },
			'pt-BR'
		);
		expect(brRange).toContain('25.000');
		expect(brRange).toContain('32.000');
		expect(brRange).toContain('/mês');

		expect(formatUsd(0.0184)).toBe('$0.0184');
	});
});
