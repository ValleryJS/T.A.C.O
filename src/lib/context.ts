import type { Announcement, EventId, Settings, ShipState } from './types';
import { eventCatalog } from './events';

const MAX_GAP = 2500;
const CRITICAL_DWELL = 20000;
const RECOVERY_DWELL = 3000;
const DAMAGE_WINDOW = 6000;
type CriticalState = {since:number|null;sent:boolean};
type HullPoint = {at:number;value:number};
const criticalState=():CriticalState=>({since:null,sent:false});
function percent(v:unknown):v is number {
  return typeof v==='number'&&Number.isFinite(v)&&v>=0&&v<=100;
}
export class ContextMonitor {
  private lastAt:number|null=null;
  private name:string|undefined;
  private shields=criticalState();
  private hull=criticalState();
  private shieldWasLow=false;
  private recoverySince:number|null=null;
  private damage:HullPoint[]=[];
  private lastHull:number|null=null;
  private lastLoss:number|null=null;
  private deteriorationSent=false;

  reset(){
    this.lastAt=null;this.name=undefined;
    this.shields=criticalState();this.hull=criticalState();
    this.shieldWasLow=false;this.recoverySince=null;
    this.damage=[];this.lastHull=null;this.lastLoss=null;this.deteriorationSent=false;
  }

  update(frame:ShipState,settings:Settings,now:number):Announcement[]{
    const result:Announcement[]=[];
    if(!Number.isFinite(now)){this.reset();return result;}
    if(this.lastAt!==null&&(now<this.lastAt||now-this.lastAt>MAX_GAP))this.reset();
    if(frame.name&&this.name&&frame.name!==this.name)this.reset();
    this.name=frame.name??this.name;this.lastAt=now;
    const add=(id:EventId)=>{
      const e=eventCatalog[id];
      if(!settings.enabled||settings.mutedEvents.includes(id)||(settings.chatter==='quiet'&&e.priority==='routine')||(e.talkativeOnly&&settings.chatter!=='talkative'))return;
      result.push({id,priority:e.priority,text:e.lines[settings.persona==='redline'?0:1],at:frame.timestamp});
    };
    const critical=(value:unknown,state:CriticalState,id:EventId)=>{
      if(!percent(value)||value>10){state.since=null;state.sent=false;return;}
      if(state.since===null){state.since=now;return;}
      if(!state.sent&&now-state.since>=CRITICAL_DWELL){state.sent=true;add(id);}
    };
    critical(frame.shields,this.shields,'shields_still_critical');
    critical(frame.hull,this.hull,'hull_still_critical');

    // Recovery requires an observed low state and a sustained, measured improvement.
    if(!percent(frame.shields)){this.shieldWasLow=false;this.recoverySince=null;}
    else if(frame.shields<=25){this.shieldWasLow=true;this.recoverySince=null;}
    else if(frame.shields>=99){this.shieldWasLow=false;this.recoverySince=null;}
    else if(this.shieldWasLow&&frame.shields>=50){
      this.recoverySince??=now;
      if(now-this.recoverySince>=RECOVERY_DWELL){
        this.shieldWasLow=false;this.recoverySince=null;add('shields_recovering');
      }
    }else this.recoverySince=null;

    // A measured downward trend, not an inferred attacker or combat event.
    if(!percent(frame.hull)){
      this.damage=[];this.lastHull=null;this.lastLoss=null;this.deteriorationSent=false;
    }else{
      const value=frame.hull;
      if(this.lastHull!==null&&value>this.lastHull+0.5){
        this.damage=[];this.lastLoss=null;this.deteriorationSent=false;
      }
      if(this.lastHull!==null&&value<this.lastHull-0.5)this.lastLoss=now;
      if(this.lastLoss!==null&&now-this.lastLoss>=8000)this.deteriorationSent=false;
      this.lastHull=value;
      // Downsample to one observation per 250 ms, retaining the newest measurement.
      this.damage=this.damage.filter(p=>now-p.at<=DAMAGE_WINDOW);
      const last=this.damage.at(-1);
      if(!last||now-last.at>=250)this.damage.push({at:now,value});
      const first=this.damage[0];
      const drops=this.damage.slice(1).filter((p,i)=>this.damage[i].value-p.value>0.5).length;
      if(!this.deteriorationSent&&first&&now-first.at>=1000&&first.value-value>=10&&drops>=2&&value>25){
        this.deteriorationSent=true;add('hull_deteriorating');
      }
    }
    return result;
  }
}
