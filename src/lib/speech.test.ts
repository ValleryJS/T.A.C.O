import { expect, it } from 'vitest';
import { canPreempt } from './speech';
it('allows critical warning to interrupt routine', () => expect(canPreempt('routine','critical')).toBe(true));
it('does not allow routine speech to interrupt a critical warning', () => expect(canPreempt('critical','routine')).toBe(false));
