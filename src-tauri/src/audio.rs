use rodio::{buffer::SamplesBuffer, Decoder, OutputStream, OutputStreamBuilder, Sink};
use cpal::traits::{DeviceTrait, HostTrait};
use serde::Serialize;
use crate::{live::{self,Engine,LiveSettings,Pending},local_speech::LocalSpeech,telemetry::ShipState};
use std::{io::Cursor, sync::{Arc, atomic::{AtomicBool, AtomicU64, Ordering}, mpsc::{self, Receiver, SyncSender, RecvTimeoutError}}, time::{Duration, Instant}};
use tauri::{ipc::Channel, AppHandle, Emitter, State};
use std::{collections::VecDeque,sync::Mutex};

const RATE: u32 = 44100;

#[derive(Clone, Copy, Debug, PartialEq)]
enum Tone { RadarLock, MissileIncoming }
fn tone_from_id(id: &str) -> Option<Tone> {
    match id { "radar_lock" => Some(Tone::RadarLock), "missile_incoming" => Some(Tone::MissileIncoming), _ => None }
}

// Original fictional cockpit cues; not a reproduction of military equipment audio.
fn tone_samples(tone: Tone) -> Vec<f32> {
    let (length, period, pulse, low, high) = match tone {
        Tone::RadarLock => (2.0_f32, 0.50_f32, 0.28_f32, 710.0_f32, 910.0_f32),
        Tone::MissileIncoming => (2.4_f32, 0.24_f32, 0.16_f32, 960.0_f32, 1410.0_f32),
    };
    (0..(length * RATE as f32) as usize).map(|i| {
        let t = i as f32 / RATE as f32;
        let p = t % period;
        if p >= pulse { return 0.0; }
        let envelope = (p / 0.012).min(1.0) * ((pulse - p) / 0.025).min(1.0);
        let phase = std::f32::consts::TAU * (low * p + (high-low) * p*p / (2.0*pulse));
        let sample = phase.sin() + 0.18 * (phase*2.0).sin();
        0.19 * envelope * sample
    }).collect()
}

#[derive(Clone, Serialize)]
#[serde(tag="kind",rename_all="snake_case")]
pub enum AudioEvent{Started,Finished,Failed{message:String}}

enum Sound{Tone(Tone),Recording(Vec<u8>),Speech{line:&'static str,military:bool}}
struct Request{token:u64,sound:Sound,device:Option<String>,volume:f32,channel:Channel<AudioEvent>}
enum Message{Play(Request),Stop(u64),Volume(u64,f32),Wake}
#[derive(Default)]
struct Inbox {
    settings:LiveSettings,
    settings_revision:u64,
    epoch:u64,
    suspended:bool,
    demo:bool,
    demo_frame:Option<ShipState>,
    demo_started:Option<Instant>,
    frames:VecDeque<(Instant,ShipState)>,
    app:Option<AppHandle>,
}
impl Inbox{
    fn reset(&mut self){self.epoch=self.epoch.wrapping_add(1);self.frames.clear();}
}
pub struct AudioState{
    tx:SyncSender<Message>,muted:Arc<AtomicBool>,cancelled:Arc<AtomicU64>,inbox:Arc<Mutex<Inbox>>,
}
enum Owner{Preview{token:u64,channel:Channel<AudioEvent>},Live(Pending)}
enum Source{Media{sink:Sink,_stream:OutputStream},Speech(LocalSpeech)}
impl Source{
    fn stop(&self){match self{Self::Media{sink,..}=>sink.stop(),Self::Speech(v)=>v.stop()}}
    fn finished(&self)->bool{match self{Self::Media{sink,..}=>sink.empty(),Self::Speech(v)=>v.finished()}}
    fn set_volume(&self,v:f32){match self{Self::Media{sink,..}=>sink.set_volume(v),Self::Speech(s)=>s.volume(v)}}
}
struct Playing{owner:Owner,source:Source,started:Instant}
impl Default for AudioState{
    fn default()->Self{
        let(tx,rx)=mpsc::sync_channel(64);
        let muted=Arc::new(AtomicBool::new(false));
        let cancelled=Arc::new(AtomicU64::new(0));
        let inbox=Arc::new(Mutex::new(Inbox::default()));
        let(m,c,i)=(muted.clone(),cancelled.clone(),inbox.clone());
        std::thread::spawn(move||worker(rx,m,c,i));
        Self{tx,muted,cancelled,inbox}
    }
}
impl AudioState{
    fn send(&self,m:Message)->Result<(),String>{self.tx.try_send(m).map_err(|_|"Native audio worker unavailable or busy".into())}
    pub fn mute(&self,muted:bool){
        self.muted.store(muted,Ordering::SeqCst);
        if let Ok(mut i)=self.inbox.lock(){i.reset();}
        let _=self.send(Message::Wake);
    }
    pub fn reset_live(&self){
        if let Ok(mut i)=self.inbox.lock(){if !i.demo{i.reset();}}
        let _=self.send(Message::Wake);
    }
    pub fn observe(&self,frame:ShipState){
        if self.muted.load(Ordering::SeqCst){return;}
        if let Ok(mut i)=self.inbox.lock(){
            if i.suspended||!i.settings.enabled{return;}
            // A stalled worker must not reconstruct continuity from dropped samples.
            if i.frames.len()>=64{i.reset();}
            i.frames.push_back((Instant::now(),frame));
        }
    }
}
fn stop(active:&mut Option<Playing>,reason:Option<&str>){
    if let Some(p)=active.take(){
        p.source.stop();
        if let Owner::Preview{channel,..}=p.owner{
            let _=channel.send(match reason{Some(message)=>AudioEvent::Failed{message:message.into()},None=>AudioEvent::Finished});
        }
    }
}
fn output_devices()->Result<Vec<String>,String>{
    let mut names:Vec<String>=cpal::default_host().output_devices().map_err(|e|e.to_string())?.filter_map(|d|d.name().ok()).collect();
    names.sort();names.dedup();Ok(names)
}
fn stream_for(device:Option<&str>)->Result<OutputStream,String>{
    if let Some(name)=device {
        let mut matches=cpal::default_host().output_devices().map_err(|e|e.to_string())?.filter(|d|d.name().ok().as_deref()==Some(name));
        let device=matches.next().ok_or("Selected output device is unavailable")?;
        if matches.next().is_some(){return Err("Multiple outputs share this name; choose system default or rename the device".into());}
        OutputStreamBuilder::from_device(device).and_then(|b|b.open_stream()).map_err(|e|e.to_string())
    }else{OutputStreamBuilder::open_default_stream().map_err(|e|e.to_string())}
}
fn voice_sound(app:&AppHandle,id:&str,persona:&str)->Result<Sound,String>{
    let line=live::line(id,persona).ok_or("Unknown recording")?;
    if let Some(asset)=app.asset_resolver().get(format!("voices/{persona}/{id}.mp3")){
        if !asset.mime_type.starts_with("text/html"){
            if asset.bytes.len()>2*1024*1024{return Err("Recording exceeds size limit".into());}
            return Ok(Sound::Recording(asset.bytes));
        }
    }
    Ok(Sound::Speech{line,military:persona=="military"})
}
fn begin(sound:Sound,device:Option<&str>,volume:f32)->Result<Source,String>{
    if let Sound::Speech{line,military}=sound{return LocalSpeech::start(line,military,volume).map(Source::Speech);}
    let stream=stream_for(device)?;
    let sink=Sink::connect_new(stream.mixer());
    sink.set_volume(volume.clamp(0.0,1.0));
    match sound{
        Sound::Tone(t)=>sink.append(SamplesBuffer::new(1,RATE,tone_samples(t))),
        Sound::Recording(bytes)=>sink.append(Decoder::try_from(Cursor::new(bytes)).map_err(|e|e.to_string())?),
        Sound::Speech{..}=>unreachable!(),
    }
    Ok(Source::Media{sink,_stream:stream})
}
fn worker(rx:Receiver<Message>,mute:Arc<AtomicBool>,cancelled:Arc<AtomicU64>,inbox:Arc<Mutex<Inbox>>){
    let mut active:Option<Playing>=None;
    let mut engine=Engine::default();
    let mut epoch=0_u64;
    let mut latest=0_u64;
    let mut last_volume=0.8;
    let mut incoming:Option<Message>=None;
    let mut last_demo_tick:Option<Instant>=None;
    loop{
        let (settings,suspended,demo,revision,frames,app)=match inbox.lock(){
            Ok(mut i)=>{
                let now=Instant::now();
                if i.demo&&i.demo_started.is_some_and(|t|now.saturating_duration_since(t)>=Duration::from_secs(120)){
                    i.demo=false;i.suspended=false;i.demo_frame=None;i.demo_started=None;i.reset();
                    if let Some(app)=&i.app{let _=app.emit("sentinel://demo-ended",());}
                }
                if i.demo&&last_demo_tick.is_none_or(|t|now.saturating_duration_since(t)>=Duration::from_millis(100)){
                    if let Some(mut f)=i.demo_frame.clone(){
                        f.timestamp=std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).unwrap_or_default().as_millis();
                        i.frames.push_back((now,f));
                    }
                    last_demo_tick=Some(now);
                }else if !i.demo{last_demo_tick=None;}
                (i.settings.clone(),i.suspended,i.demo,i.epoch,std::mem::take(&mut i.frames),i.app.clone())
            },
            Err(_)=>break,
        };
        let now=Instant::now();
        if revision!=epoch{
            epoch=revision;engine.reset();
            if active.as_ref().is_some_and(|p|matches!(&p.owner,Owner::Live(_))){stop(&mut active,None);}
        }
        let muted=mute.load(Ordering::SeqCst)||!settings.enabled;
        if muted{engine.reset();stop(&mut active,Some("Audio muted"));}
        else if !suspended||demo{
            for(at,frame)in frames{
                if now.saturating_duration_since(at)<=Duration::from_secs(3)&&engine.observe(frame,at,&settings){if active.as_ref().is_some_and(|p|matches!(&p.owner,Owner::Live(_))){stop(&mut active,None);}}
            }
            if engine.prune(now,&settings)&&active.as_ref().is_some_and(|p|matches!(&p.owner,Owner::Live(_))){stop(&mut active,None);}
        }else{engine.reset();}
        if let Some(p)=&active{
            if matches!(&p.owner,Owner::Preview{token,..} if *token<=cancelled.load(Ordering::SeqCst)){stop(&mut active,None);}
        }
        if active.as_ref().is_some_and(|p|p.source.finished()||p.started.elapsed()>Duration::from_secs(20)){stop(&mut active,None);}
        if last_volume!=settings.volume{
            if let Some(p)=&active{if matches!(&p.owner,Owner::Live(_)){p.source.set_volume(settings.volume);}}
            last_volume=settings.volume;
        }
        if let Some(p)=&active{if let Owner::Live(event)=&p.owner{engine.discard_duplicate(event.id);}}
        if !muted&&(!suspended||demo){
            if let(Some(next),Some(app))=(engine.next(),app.as_ref()){
                let can_play=match active.as_ref().map(|p|&p.owner){None|Some(Owner::Preview{..})=>true,Some(Owner::Live(p))=>next.priority>p.priority};
                if can_play{
                    let event=engine.pop().unwrap();
                    stop(&mut active,Some("Live announcement took priority"));
                    match voice_sound(app,event.id,&settings.persona).and_then(|sound|begin(sound,settings.audio_device.as_deref(),settings.volume)){
                        Ok(source)=>{
                            // A mute or mode change during output initialization invalidates playback.
                            let valid=!mute.load(Ordering::SeqCst)&&inbox.lock().is_ok_and(|i|i.epoch==epoch&&i.settings.enabled&&(!i.suspended||i.demo));
                            if valid{
                                engine.started(event,Instant::now());
                                let text=live::line(event.id,&settings.persona).unwrap_or_default().to_owned();
                                let _=app.emit("sentinel://announcement",live::Announcement{id:event.id.into(),priority:event.priority,text,at:event.timestamp,source:if demo{"simulation"}else{"live"}});
                                active=Some(Playing{owner:Owner::Live(event),source,started:Instant::now()});
                            }else{source.stop();}
                        }
                        Err(message)=>{let _=app.emit("sentinel://audio-error",message);}
                    }
                }
            }
        }
        // Every external preview is arbitrated by the same worker as live warnings.
        if let Some(message)=incoming.take(){
            match message{
                Message::Play(r)=>{
                    let busy=matches!(active.as_ref().map(|p|&p.owner),Some(Owner::Live(_)))||engine.next().is_some();
                    if muted||busy||r.token<=latest||r.token<=cancelled.load(Ordering::SeqCst){
                        let _=r.channel.send(AudioEvent::Failed{message:if busy{"Live announcements are busy"}else{"Playback cancelled or muted"}.into()});
                    }else{
                        latest=r.token;stop(&mut active,None);
                        match begin(r.sound,r.device.as_deref(),r.volume){
                            Ok(source)=>{
                                if mute.load(Ordering::SeqCst)||r.token<=cancelled.load(Ordering::SeqCst)||inbox.lock().map_or(true,|i|!i.settings.enabled){
                                    source.stop();let _=r.channel.send(AudioEvent::Failed{message:"Playback cancelled or muted".into()});
                                }else{
                                    let _=r.channel.send(AudioEvent::Started);
                                    active=Some(Playing{owner:Owner::Preview{token:r.token,channel:r.channel},source,started:Instant::now()});
                                }
                            }
                            Err(message)=>{let _=r.channel.send(AudioEvent::Failed{message});}
                        }
                    }
                }
                Message::Stop(token)=>{latest=latest.max(token);if active.as_ref().is_some_and(|p|matches!(&p.owner,Owner::Preview{token:t,..} if *t==token)){stop(&mut active,None);}}
                Message::Volume(token,volume)=>{if let Some(p)=&active{if matches!(&p.owner,Owner::Preview{token:t,..} if *t==token){p.source.set_volume(volume);}}}
                Message::Wake=>{}
            }
        }
        match rx.recv_timeout(Duration::from_millis(25)){
            Ok(message)=>incoming=Some(message),
            Err(RecvTimeoutError::Disconnected)=>break,
            Err(RecvTimeoutError::Timeout)=>{}
        }
    }
    stop(&mut active,None);
}
#[tauri::command]
pub fn configure_live_audio(app:AppHandle,state:State<'_,AudioState>,settings:LiveSettings,revision:u64)->Result<(),String>{
    settings.validate()?;
    let mut i=state.inbox.lock().map_err(|_|"Native audio state unavailable")?;
    if revision<=i.settings_revision{return Ok(());}
    let mut old=i.settings.clone();old.volume=settings.volume;
    if old!=settings{i.reset();}
    i.settings=settings;i.settings_revision=revision;i.app=Some(app);
    drop(i);let _=state.send(Message::Wake);Ok(())
}
#[tauri::command]
pub fn suspend_live_audio(state:State<'_,AudioState>,suspended:bool)->Result<(),String>{
    let mut i=state.inbox.lock().map_err(|_|"Native audio state unavailable")?;
    if i.suspended!=suspended||i.demo{i.suspended=suspended;i.demo=false;i.demo_frame=None;i.demo_started=None;i.reset();}
    drop(i);let _=state.send(Message::Wake);Ok(())
}
#[tauri::command]
pub fn native_demo_step(state:State<'_,AudioState>,index:usize)->Result<ShipState,String>{
    if index>=7{return Err("Invalid demonstration step".into());}
    let mut i=state.inbox.lock().map_err(|_|"Native audio state unavailable")?;
    if !i.suspended{return Err("Suspend live announcements before starting a demonstration".into());}
    if !i.demo||index==0{i.reset();i.demo=true;i.demo_started=Some(Instant::now());}
    let frame=crate::live_demo::frame(index);
    if i.frames.len()>=64{i.reset();}
    i.demo_frame=Some(frame.clone());
    i.frames.push_back((Instant::now(),frame.clone()));
    drop(i);let _=state.send(Message::Wake);Ok(frame)
}
#[tauri::command]
pub fn native_audio_devices()->Result<Vec<String>,String>{output_devices()}
#[tauri::command]
pub fn native_audio_play(app:AppHandle,state:State<'_,AudioState>,token:u64,kind:String,id:String,persona:Option<String>,device:Option<String>,volume:f32,on_event:Channel<AudioEvent>)->Result<(),String>{
    if !volume.is_finite()||!(0.0..=1.0).contains(&volume)||token==0{return Err("Invalid playback settings".into());}
    let sound=match kind.as_str(){
        "tone"=>Sound::Tone(tone_from_id(&id).ok_or("Unknown warning tone")?),
        "recording"=>{let p=persona.as_deref().ok_or("Missing persona")?;if !["redline","military"].contains(&p){return Err("Unknown persona".into());}voice_sound(&app,&id,p)?}
        _=>return Err("Unknown audio kind".into()),
    };
    if state.muted.load(Ordering::SeqCst){return Err("Native audio is muted".into());}
    state.send(Message::Play(Request{token,sound,device,volume,channel:on_event}))
}
#[tauri::command]
pub fn native_audio_stop(state:State<'_,AudioState>,token:u64)->Result<(),String>{state.cancelled.fetch_max(token,Ordering::SeqCst);let _=state.send(Message::Stop(token));Ok(())}
#[tauri::command]
pub fn native_audio_volume(state:State<'_,AudioState>,token:u64,volume:f32)->Result<(),String>{
    if !volume.is_finite()||!(0.0..=1.0).contains(&volume){return Err("Invalid volume".into());}
    state.send(Message::Volume(token,volume))
}
#[cfg(test)]
mod tests{
    use super::*;
    #[test]fn warning_tones_are_distinct_bounded_and_finite(){
        let a=tone_samples(Tone::RadarLock);let b=tone_samples(Tone::MissileIncoming);
        assert_ne!(a,b);assert_eq!(a.len(),88200);
        for tone in [&a,&b]{assert!(tone.iter().all(|v|v.is_finite()&&v.abs()<0.25));assert!(tone.iter().any(|v|v.abs()>0.1));assert_eq!(tone[0],0.0);}
    }
    #[test]fn only_known_tones_are_accepted(){assert_eq!(tone_from_id("radar_lock"),Some(Tone::RadarLock));assert!(tone_from_id("../other").is_none());}
}
