use crate::telemetry::ShipState;
use serde::{Deserialize,Serialize};
use std::{collections::{HashMap,VecDeque},sync::OnceLock,time::{Duration,Instant}};

#[derive(Clone,Debug,Deserialize,PartialEq)]
#[serde(rename_all="camelCase")]
pub struct LiveSettings {
    pub enabled:bool,
    pub persona:String,
    pub chatter:String,
    pub volume:f32,
    pub muted_events:Vec<String>,
    pub audio_device:Option<String>,
    #[serde(default)] pub ship_profiles:HashMap<String,Vec<String>>,
}
impl Default for LiveSettings{
    fn default()->Self{Self{enabled:false,persona:"redline".into(),chatter:"balanced".into(),volume:0.8,muted_events:vec![],audio_device:None,ship_profiles:HashMap::new()}}
}
impl LiveSettings{
    pub fn validate(&self)->Result<(),String>{
        if !["redline","military"].contains(&self.persona.as_str())||!["quiet","balanced","talkative"].contains(&self.chatter.as_str())||!self.volume.is_finite()||!(0.0..=1.0).contains(&self.volume)||self.muted_events.len()>100||self.ship_profiles.len()>100||self.ship_profiles.iter().any(|(key,ids)|key.is_empty()||key.len()>800||ids.len()>100)||self.audio_device.as_ref().is_some_and(|s|s.len()>2048){return Err("Invalid native voice settings".into());}Ok(())
    }
}
#[derive(Clone,Copy,Debug,Deserialize,Serialize,PartialEq,Eq,PartialOrd,Ord)]
#[serde(rename_all="lowercase")]
pub enum Priority{Routine,Caution,Critical}
#[derive(Debug,Deserialize)]
#[serde(rename_all="camelCase")]
pub struct Definition{pub priority:Priority,pub lines:[String;2],#[serde(default)] pub talkative_only:bool}
pub fn catalog()->&'static HashMap<String,Definition>{
    static CATALOG:OnceLock<HashMap<String,Definition>>=OnceLock::new();
    CATALOG.get_or_init(||serde_json::from_str(include_str!("event_catalog.json")).expect("validated event catalogue"))
}
pub fn definition(id:&str)->Option<&'static Definition>{catalog().get(id)}
pub fn line(id:&str,persona:&str)->Option<&'static str>{definition(id).map(|d|d.lines[usize::from(persona=="military")].as_str())}
#[derive(Clone,Serialize)]
pub struct Announcement{pub id:String,pub priority:Priority,pub text:String,pub at:u128,pub source:&'static str}
#[derive(Clone,Copy,Debug)]
pub struct Pending{pub id:&'static str,pub priority:Priority,pub at:Instant,pub timestamp:u128}
fn allowed(p:&Pending,s:&LiveSettings,frame:Option<&ShipState>)->bool {
    let profile=frame.and_then(|f|f.class_name.as_ref().or(f.name.as_ref())).and_then(|key|s.ship_profiles.get(key));
    s.enabled&&!s.muted_events.iter().any(|id|id==p.id)&&!profile.is_some_and(|ids|ids.iter().any(|id|id==p.id))&&!(s.chatter=="quiet"&&p.priority==Priority::Routine)&&(!definition(p.id).is_some_and(|d|d.talkative_only)||s.chatter=="talkative")
}
fn valid(v:Option<f32>)->Option<f32>{v.filter(|n|n.is_finite()&&(0.0..=100.0).contains(n))}
fn threshold(old:Option<f32>,new:Option<f32>,low:&'static str,critical:&'static str,out:&mut Vec<&'static str>){
    if let (Some(a),Some(b))=(valid(old),valid(new)){if a>10.0&&b<=10.0{out.push(critical)}else if a>25.0&&b<=25.0{out.push(low)}}
}
fn edges(a:&ShipState,b:&ShipState)->Vec<&'static str>{
    let mut out=vec![];
    threshold(a.shields,b.shields,"shields_low","shields_critical",&mut out);
    threshold(a.hull,b.hull,"hull_low","hull_critical",&mut out);
    threshold(a.hydrogen,b.hydrogen,"fuel_low","fuel_critical",&mut out);
    threshold(a.quantum_fuel,b.quantum_fuel,"quantum_fuel_low","quantum_fuel_critical",&mut out);
    if matches!((valid(a.shields),valid(b.shields)),(Some(x),Some(y)) if x<99.0&&y>=99.0){out.push("shields_recharged");}
    if let (Some(x),Some(y))=(a.power_on,b.power_on){if x!=y{out.push(if y{"power_on"}else{"power_off"});}}
    if let (Some(x),Some(y))=(a.is_landed,b.is_landed){if x!=y{out.push(if y{"landed"}else{"flight"});}}
    if a.landing_gear.is_some()&&a.landing_gear!=b.landing_gear{match b.landing_gear{Some("deployed")=>out.push("gear_down"),Some("retracted")=>out.push("gear_up"),_=>{}}}
    if a.master_mode.is_some()&&a.master_mode!=b.master_mode{match b.master_mode{Some("NAV")=>out.push("nav"),Some("SCM")=>out.push("scm"),Some("STEALTH")=>out.push("stealth"),_=>{}}}
    if a.vtol.is_some()&&a.vtol!=b.vtol{match b.vtol{Some("deployed")=>out.push("vtol_on"),Some("retracted")=>out.push("vtol_off"),_=>{}}}
    for (old,new,id) in [(a.boost_critical,b.boost_critical,"boost_critical"),(a.cooling_warning,b.cooling_warning,"cooling_warning"),(a.proximity_warning,b.proximity_warning,"proximity_warning")]{if old==Some(false)&&new==Some(true){out.push(id);}}
    out
}
fn relevant(id:&str,f:&ShipState)->bool{
    let within=|v:Option<f32>,a:f32,b:f32|valid(v).is_some_and(|v|v>=a&&v<=b);
    match id{
        "hull_low"=>within(f.hull,0.0,25.0),"hull_critical"|"hull_still_critical"=>within(f.hull,0.0,10.0),
        "hull_deteriorating"=>within(f.hull,25.01,100.0),
        "shields_low"=>within(f.shields,0.0,25.0),"shields_critical"|"shields_still_critical"=>within(f.shields,0.0,10.0),
        "shields_recovering"=>within(f.shields,50.0,100.0),"shields_recharged"=>within(f.shields,99.0,100.0),
        "fuel_low"=>within(f.hydrogen,0.0,25.0),"fuel_critical"=>within(f.hydrogen,0.0,10.0),
        "quantum_fuel_low"=>within(f.quantum_fuel,0.0,25.0),"quantum_fuel_critical"=>within(f.quantum_fuel,0.0,10.0),
        "boost_critical"=>f.boost_critical==Some(true),"cooling_warning"=>f.cooling_warning==Some(true),"proximity_warning"=>f.proximity_warning==Some(true),
        "power_on"=>f.power_on==Some(true),"power_off"=>f.power_on==Some(false),
        "flight"=>f.is_landed==Some(false),"landed"=>f.is_landed==Some(true),
        "gear_down"=>f.landing_gear==Some("deployed"),"gear_up"=>f.landing_gear==Some("retracted"),
        "vtol_on"=>f.vtol==Some("deployed"),"vtol_off"=>f.vtol==Some("retracted"),
        "nav"=>f.master_mode==Some("NAV"),"scm"=>f.master_mode==Some("SCM"),"stealth"=>f.master_mode==Some("STEALTH"),
        _=>false,
    }
}
#[derive(Default)]
struct Dwell{since:Option<Instant>,sent:bool}
impl Dwell{
    fn update(&mut self,v:Option<f32>,now:Instant)->bool{
        if !valid(v).is_some_and(|n|n<=10.0){*self=Self::default();return false;}
        let since=*self.since.get_or_insert(now);
        if !self.sent&&now.duration_since(since)>=Duration::from_secs(20){self.sent=true;true}else{false}
    }
}
#[derive(Default)]
struct Context{
    hull:Dwell,shields:Dwell,shield_low:bool,recovery:Option<Instant>,
    damage:VecDeque<(Instant,f32)>,last_hull:Option<f32>,last_loss:Option<Instant>,trend_sent:bool,
}
impl Context{
    fn update(&mut self,f:&ShipState,now:Instant,out:&mut Vec<&'static str>){
        if self.hull.update(f.hull,now){out.push("hull_still_critical");}
        if self.shields.update(f.shields,now){out.push("shields_still_critical");}
        match valid(f.shields){
            None=>{self.shield_low=false;self.recovery=None;}
            Some(v) if v<=25.0=>{self.shield_low=true;self.recovery=None;}
            Some(v) if v>=99.0=>{self.shield_low=false;self.recovery=None;}
            Some(v) if self.shield_low&&v>=50.0=>{
                let since=*self.recovery.get_or_insert(now);
                if now.duration_since(since)>=Duration::from_secs(3){self.shield_low=false;self.recovery=None;out.push("shields_recovering");}
            }
            _=>self.recovery=None,
        }
        if let Some(v)=valid(f.hull){
            if self.last_hull.is_some_and(|p|v>p+0.5){self.damage.clear();self.last_loss=None;self.trend_sent=false;}
            if self.last_hull.is_some_and(|p|v<p-0.5){self.last_loss=Some(now);}
            if self.last_loss.is_some_and(|t|now.duration_since(t)>=Duration::from_secs(8)){self.trend_sent=false;}
            self.last_hull=Some(v);
            while self.damage.front().is_some_and(|(t,_)|now.duration_since(*t)>Duration::from_secs(6)){self.damage.pop_front();}
            if self.damage.back().is_none_or(|(t,_)|now.duration_since(*t)>=Duration::from_millis(250)){self.damage.push_back((now,v));}
            let drops=self.damage.iter().zip(self.damage.iter().skip(1)).filter(|(a,b)|a.1-b.1>0.5).count();
            if !self.trend_sent&&v>25.0&&drops>=2&&self.damage.front().is_some_and(|(t,x)|now.duration_since(*t)>=Duration::from_secs(1)&&*x-v>=10.0){self.trend_sent=true;out.push("hull_deteriorating");}
        }else{self.damage.clear();self.last_hull=None;self.last_loss=None;self.trend_sent=false;}
    }
}
#[derive(Default)]
pub struct Engine{
    previous:Option<ShipState>,last:Option<Instant>,context:Context,
    pending:Vec<Pending>,cooldowns:HashMap<&'static str,Instant>,
}
fn ttl(p:Priority)->Duration{Duration::from_secs(match p{Priority::Routine=>5,Priority::Caution=>15,Priority::Critical=>30})}
fn cooldown(p:Priority)->Duration{Duration::from_secs(if p==Priority::Critical{15}else{45})}
fn supersedes(new:&str,old:&str)->bool{
    matches!((new,old),("hull_critical"|"hull_still_critical","hull_low"|"hull_deteriorating")|("shields_critical"|"shields_still_critical","shields_low")|("fuel_critical","fuel_low")|("quantum_fuel_critical","quantum_fuel_low"))
}
impl Engine{
    pub fn reset(&mut self){*self=Self::default();}
    pub fn observe(&mut self,frame:ShipState,at:Instant,s:&LiveSettings)->bool{
        let reset=self.last.is_some_and(|t|at<t||at.duration_since(t)>Duration::from_millis(2500))||self.previous.as_ref().is_some_and(|p|matches!((&p.name,&frame.name),(Some(a),Some(b)) if a!=b)||matches!((&p.class_name,&frame.class_name),(Some(a),Some(b)) if a!=b));
        if reset{self.reset();}
        let mut ids=self.previous.as_ref().map(|p|edges(p,&frame)).unwrap_or_default();
        self.context.update(&frame,at,&mut ids);
        self.pending.retain(|p|relevant(p.id,&frame));
        for id in ids{
            let Some(d)=definition(id)else{continue;};
            let p=Pending{id,priority:d.priority,at,timestamp:frame.timestamp};
            if !allowed(&p,s,Some(&frame))||self.cooldowns.get(id).is_some_and(|t|at.saturating_duration_since(*t)<cooldown(p.priority))||self.pending.iter().any(|q|q.id==id||supersedes(q.id,id)){continue;}
            self.pending.retain(|q|!supersedes(id,q.id));self.pending.push(p);
        }
        self.pending.sort_by(|a,b|b.priority.cmp(&a.priority));self.pending.truncate(4);
        self.last=Some(at);self.previous=Some(frame);reset
    }
    pub fn prune(&mut self,now:Instant,s:&LiveSettings)->bool{
        if self.last.is_some_and(|t|now.saturating_duration_since(t)>Duration::from_secs(3)){self.reset();return true;}
        let frame=self.previous.as_ref();
        self.pending.retain(|p|allowed(p,s,frame)&&now.saturating_duration_since(p.at)<=ttl(p.priority));false
    }
    pub fn next(&self)->Option<Pending>{self.pending.first().copied()}
    pub fn pop(&mut self)->Option<Pending>{if self.pending.is_empty(){None}else{Some(self.pending.remove(0))}}
    pub fn started(&mut self,p:Pending,now:Instant){self.cooldowns.insert(p.id,now);}
    pub fn discard_duplicate(&mut self,id:&str){self.pending.retain(|p|p.id!=id);}
}

#[cfg(test)]
mod tests{
    use super::*;
    fn s()->LiveSettings{LiveSettings{enabled:true,..Default::default()}}
    fn frame(hull:f32)->ShipState{ShipState{hull:Some(hull),name:Some("test".into()),..Default::default()}}
    #[test]fn rules_detect_known_transitions_and_prioritize(){
        let now=Instant::now();let mut e=Engine::default();
        e.observe(ShipState{shields:Some(70.0),vtol:Some("retracted"),boost_critical:Some(false),..frame(90.0)},now,&s());
        e.observe(ShipState{shields:Some(5.0),vtol:Some("deployed"),boost_critical:Some(true),..frame(90.0)},now+Duration::from_secs(1),&s());
        assert_eq!(e.pop().unwrap().id,"shields_critical");assert_eq!(e.pop().unwrap().id,"boost_critical");assert_eq!(e.pop().unwrap().id,"vtol_on");
    }
    #[test]fn does_not_count_gaps_or_missing_values(){
        let now=Instant::now();let mut e=Engine::default();
        e.observe(frame(5.0),now,&s());e.observe(frame(5.0),now+Duration::from_secs(21),&s());
        assert!(e.next().is_none());
        for i in 22..=41{e.observe(frame(5.0),now+Duration::from_secs(i),&s());}
        assert_eq!(e.pop().unwrap().id,"hull_still_critical");
    }
    #[test]fn recovery_cancels_pending_warning(){
        let now=Instant::now();let mut e=Engine::default();
        e.observe(frame(90.0),now,&s());e.observe(frame(8.0),now+Duration::from_secs(1),&s());assert!(e.next().is_some());
        e.observe(frame(90.0),now+Duration::from_secs(2),&s());assert!(e.next().is_none());
    }
    #[test]fn native_vessel_mutes_do_not_affect_other_classes(){
        let now=Instant::now();let mut e=Engine::default();let mut settings=s();
        settings.ship_profiles.insert("A".into(),vec!["hull_critical".into()]);
        e.observe(ShipState{class_name:Some("A".into()),..frame(90.0)},now,&settings);
        e.observe(ShipState{class_name:Some("A".into()),..frame(5.0)},now+Duration::from_secs(1),&settings);assert!(e.next().is_none());
        e.observe(ShipState{class_name:Some("B".into()),..frame(90.0)},now+Duration::from_secs(2),&settings);
        e.observe(ShipState{class_name:Some("B".into()),..frame(5.0)},now+Duration::from_secs(3),&settings);assert_eq!(e.pop().unwrap().id,"hull_critical");
    }
    #[test]fn native_catalogue_has_all_scripts(){assert_eq!(catalog().len(),27);for d in catalog().values(){assert!(d.lines.iter().all(|l|!l.is_empty()));}}
}
