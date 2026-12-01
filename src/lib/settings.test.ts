import { expect, it } from 'vitest';
import { defaults, normalizeSettings } from './settings';
it('rejects invalid stored settings', () => expect(normalizeSettings({ persona: 'invalid', volume: 300 })).toEqual(defaults));
it('accepts known preferences', () => expect(normalizeSettings({ persona: 'military', chatter: 'quiet', volume: 0.4 }).persona).toBe('military'));
