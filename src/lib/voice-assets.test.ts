import {expect,it} from 'vitest';
import {parseVoiceManifest} from './voice-assets';
import {eventIds} from './events';
function fixture(){return {version:1,entries:['redline','military'].flatMap(pack=>eventIds.map(id=>({pack,id,available:false,sha256:'a'.repeat(64),bytes:1024})))};}
it('reads an empty bundle without claiming audio exists',()=>{const v=parseVoiceManifest(fixture());expect(v.redline.size).toBe(0);expect(v.military.size).toBe(0);});
it('counts available recordings by personality',()=>{const f=fixture();f.entries[0].available=true;expect(parseVoiceManifest(f).redline.has(eventIds[0])).toBe(true);});
it('rejects duplicate or malformed entries',()=>{const f=fixture();f.entries[1]=f.entries[0];expect(()=>parseVoiceManifest(f)).toThrow();const g=fixture();g.entries[0].available=true;g.entries[0].sha256='bad';expect(()=>parseVoiceManifest(g)).toThrow();});
