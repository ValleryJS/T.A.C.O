import { expect, it } from 'vitest';
import { defaults, normalizeSettings, shipSettings, normalizeProfiles } from './settings';
it('rejects invalid stored settings', () => expect(normalizeSettings({ persona: 'invalid', volume: 300 })).toEqual(defaults));
it('accepts known preferences', () => expect(normalizeSettings({ persona: 'military', chatter: 'quiet', volume: 0.4 }).persona).toBe('military'));

it('preserves new event preferences when loading existing settings', () => expect(normalizeSettings({ mutedEvents: ['fuel_critical','quantum_fuel_low','stealth','invalid'] }).mutedEvents).toEqual(['fuel_critical','quantum_fuel_low','stealth']));

it('persists valid native audio settings without changing legacy defaults',()=>{
  expect(normalizeSettings({audioDevice:'Headphones',warningVolume:0.35})).toMatchObject({audioDevice:'Headphones',warningVolume:0.35});
  expect(normalizeSettings({audioDevice:'',warningVolume:2})).toEqual(defaults);
});

it('persists valid warning repetition and ignores unknown modes',()=>{expect(normalizeSettings({warningRepeat:'repeat'}).warningRepeat).toBe('repeat');expect(normalizeSettings({warningRepeat:'forever'})).toEqual(defaults);});

it('validates vessel overrides and keeps global mutes',()=>{
  const profiles=normalizeProfiles({'ANVL_Hornet':['gear_down','gear_down','invalid'],'OTHER':['flight']});
  expect(profiles).toEqual({ANVL_Hornet:['gear_down'],OTHER:['flight']});
  const settings=normalizeSettings({...defaults,mutedEvents:['fuel_low'],shipProfiles:profiles});
  expect(shipSettings(settings,{className:'ANVL_Hornet',name:'Hornet'}).mutedEvents).toEqual(['fuel_low','gear_down']);
  expect(shipSettings(settings,{name:'Unlisted'}).mutedEvents).toEqual(['fuel_low']);
});
