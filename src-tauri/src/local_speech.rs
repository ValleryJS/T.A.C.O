// Native Windows fallback, with no network service or subprocess.
#[cfg(windows)]
mod implementation {
    use windows::{
        core::PCWSTR,
        Win32::{
            Media::Speech::{ISpVoice,SpVoice,SPF_ASYNC,SPF_PURGEBEFORESPEAK,SPF_IS_NOT_XML},
            System::{
                Com::{CoInitializeEx,CoUninitialize,CoCreateInstance,COINIT_MULTITHREADED,CLSCTX_ALL},
                Threading::WaitForSingleObject,
            },
        },
    };
    struct ComGuard;
    impl Drop for ComGuard{fn drop(&mut self){unsafe{CoUninitialize();}}}
    pub struct LocalSpeech{voice:ISpVoice,_com:ComGuard}
    impl LocalSpeech{
        pub fn start(text:&str,military:bool,volume:f32)->Result<Self,String>{
            unsafe{
                CoInitializeEx(None,COINIT_MULTITHREADED).ok().map_err(|e|e.to_string())?;
                let com=ComGuard;
                let voice:ISpVoice=CoCreateInstance(&SpVoice,None,CLSCTX_ALL).map_err(|e|e.to_string())?;
                voice.SetVolume((volume.clamp(0.0,1.0)*100.0).round() as u16).map_err(|e|e.to_string())?;
                voice.SetRate(if military{-1}else{0}).map_err(|e|e.to_string())?;
                let text:Vec<u16>=text.encode_utf16().chain(std::iter::once(0)).collect();
                voice.Speak(PCWSTR(text.as_ptr()),(SPF_ASYNC.0|SPF_PURGEBEFORESPEAK.0|SPF_IS_NOT_XML.0) as u32,None).map_err(|e|e.to_string())?;
                Ok(Self{voice,_com:com})
            }
        }
        pub fn finished(&self)->bool{unsafe{WaitForSingleObject(self.voice.SpeakCompleteEvent(),0).0==0}}
        pub fn volume(&self,v:f32){unsafe{let _=self.voice.SetVolume((v.clamp(0.0,1.0)*100.0).round() as u16);}}
        pub fn stop(&self){unsafe{let _=self.voice.Speak(PCWSTR::null(),(SPF_ASYNC.0|SPF_PURGEBEFORESPEAK.0) as u32,None);}}
    }
    impl Drop for LocalSpeech{fn drop(&mut self){self.stop();}}
}
#[cfg(not(windows))]
mod implementation{
    pub struct LocalSpeech;
    impl LocalSpeech{
        pub fn start(_: &str,_:bool,_:f32)->Result<Self,String>{Err("Native Windows speech is unavailable on this platform".into())}
        pub fn finished(&self)->bool{true}
        pub fn volume(&self,_:f32){}
        pub fn stop(&self){}
    }
}
pub use implementation::LocalSpeech;
