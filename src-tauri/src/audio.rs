use rodio::{buffer::SamplesBuffer, Decoder, OutputStream, OutputStreamBuilder, Sink};
use cpal::traits::{DeviceTrait, HostTrait};
use serde::Serialize;
use std::{io::Cursor, sync::{Arc, atomic::{AtomicBool, AtomicU64, Ordering}, mpsc::{self, Receiver, SyncSender, RecvTimeoutError}}, time::{Duration, Instant}};
use tauri::{ipc::Channel, AppHandle, State};

const RATE: u32 = 44100;
const EVENTS: &[&str] = &["power_on","power_off","gear_down","gear_up","flight","landed","nav","scm","stealth","fuel_low","fuel_critical","quantum_fuel_low","quantum_fuel_critical","shields_low","shields_critical","shields_recharged","hull_low","hull_critical","hull_deteriorating","hull_still_critical","shields_still_critical","shields_recovering"];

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
#[serde(tag="kind", rename_all="snake_case")]
pub enum AudioEvent { Started, Finished, Failed { message: String } }

enum Sound { Tone(Tone), Recording(Vec<u8>) }
struct Request { token: u64, sound: Sound, device: Option<String>, volume: f32, channel: Channel<AudioEvent> }
enum Message { Play(Request), Stop(u64), Volume(u64,f32), Mute(bool) }
pub struct AudioState { tx: SyncSender<Message>, muted: Arc<AtomicBool>, cancelled: Arc<AtomicU64> }
struct Playing {
    token: u64, sink: Sink, _stream: OutputStream, started: Instant, channel: Channel<AudioEvent>
}
impl Default for AudioState {
    fn default() -> Self {
        let (tx,rx)=mpsc::sync_channel(64);
        let muted=Arc::new(AtomicBool::new(false));
        let worker_mute=muted.clone();
        let cancelled=Arc::new(AtomicU64::new(0));
        let worker_cancel=cancelled.clone();
        std::thread::spawn(move || worker(rx,worker_mute,worker_cancel));
        Self { tx, muted, cancelled }
    }
}
impl AudioState {
    fn send(&self,m:Message)->Result<(),String>{self.tx.try_send(m).map_err(|_|"Native audio worker unavailable or busy".into())}
    pub fn mute(&self,muted:bool) { self.muted.store(muted,Ordering::SeqCst); let _=self.send(Message::Mute(muted)); }
}
fn stop(active:&mut Option<Playing>) {
    if let Some(p)=active.take(){p.sink.stop();let _=p.channel.send(AudioEvent::Finished);}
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
    } else { OutputStreamBuilder::open_default_stream().map_err(|e|e.to_string()) }
}
fn begin(r:Request)->Result<Playing,String>{
    let stream=stream_for(r.device.as_deref())?;
    let sink=Sink::connect_new(stream.mixer());
    sink.set_volume(r.volume.clamp(0.0,1.0));
    match r.sound {
        Sound::Tone(t)=>sink.append(SamplesBuffer::new(1,RATE,tone_samples(t))),
        Sound::Recording(bytes)=>sink.append(Decoder::try_from(Cursor::new(bytes)).map_err(|e|e.to_string())?),
    }
    let _=r.channel.send(AudioEvent::Started);
    Ok(Playing{token:r.token,sink,_stream:stream,started:Instant::now(),channel:r.channel})
}
fn worker(rx:Receiver<Message>,mute_flag:Arc<AtomicBool>,cancelled:Arc<AtomicU64>){
    let mut active:Option<Playing>=None;
    let mut latest=0_u64;
    loop {
        if mute_flag.load(Ordering::SeqCst)||active.as_ref().is_some_and(|p|p.token<=cancelled.load(Ordering::SeqCst)){stop(&mut active);}
        match rx.recv_timeout(Duration::from_millis(25)){
            Ok(Message::Play(r))=>{
                if mute_flag.load(Ordering::SeqCst)||r.token<=latest||r.token<=cancelled.load(Ordering::SeqCst) {let _=r.channel.send(AudioEvent::Failed{message:"Playback cancelled or muted".into()});continue;}
                latest=r.token;stop(&mut active);
                let channel=r.channel.clone();
                match begin(r){Ok(p)=>active=Some(p),Err(message)=>{let _=channel.send(AudioEvent::Failed{message});}}
            }
            Ok(Message::Stop(token))=>{
                latest=latest.max(token);
                if active.as_ref().is_some_and(|p|p.token==token){stop(&mut active);}
            }
            Ok(Message::Volume(token,volume))=>{if let Some(p)=&active {if p.token==token {p.sink.set_volume(volume.clamp(0.0,1.0));}}}
            Ok(Message::Mute(value))=>{if value {stop(&mut active);}}
            Err(RecvTimeoutError::Disconnected)=>break,
            Err(RecvTimeoutError::Timeout)=>{}
        }
        if active.as_ref().is_some_and(|p|p.sink.empty()||p.started.elapsed()>Duration::from_secs(20)){stop(&mut active);}
    }
}
#[tauri::command]
pub fn native_audio_devices()->Result<Vec<String>,String>{output_devices()}
#[tauri::command]
pub fn native_audio_play(app:AppHandle,state:State<'_,AudioState>,token:u64,kind:String,id:String,persona:Option<String>,device:Option<String>,volume:f32,on_event:Channel<AudioEvent>)->Result<(),String>{
    if !volume.is_finite()||!(0.0..=1.0).contains(&volume)||token==0{return Err("Invalid playback settings".into());}
    let sound=match kind.as_str(){
        "tone"=>Sound::Tone(tone_from_id(&id).ok_or("Unknown warning tone")?),
        "recording"=>{
            let persona=persona.as_deref().ok_or("Missing persona")?;
            if !["redline","military"].contains(&persona)||!EVENTS.contains(&id.as_str()){return Err("Unknown recording".into());}
            let path=format!("voices/{persona}/{id}.mp3");
            let asset=app.asset_resolver().get(path).ok_or("Bundled recording unavailable")?;
            if asset.mime_type.starts_with("text/html") { return Err("Bundled recording unavailable".into()); }
            if asset.bytes.len()>2*1024*1024{return Err("Recording exceeds size limit".into());}
            Sound::Recording(asset.bytes)
        }
        _=>return Err("Unknown audio kind".into())
    };
    if state.muted.load(Ordering::SeqCst){return Err("Native audio is muted".into());}
    state.send(Message::Play(Request{token,sound,device,volume,channel:on_event}))
}
#[tauri::command]
pub fn native_audio_stop(state:State<'_,AudioState>,token:u64)->Result<(),String>{
    state.cancelled.fetch_max(token,Ordering::SeqCst);
    // The atomic cancellation is authoritative even when the wake-up queue is full.
    let _=state.send(Message::Stop(token));
    Ok(())
}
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
