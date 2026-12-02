mod telemetry;
mod desktop;
mod audio;
mod live;
mod live_demo;
mod local_speech;
mod export;

#[tauri::command]
fn updater_enabled() -> bool { option_env!("SENTINEL_ENABLE_UPDATER") == Some("1") }
use std::sync::atomic::{AtomicBool, Ordering};
use tauri::{Manager, WindowEvent};

#[derive(Default)]
struct TelemetryStarted(AtomicBool);

#[tauri::command]
fn start_telemetry(app: tauri::AppHandle, started: tauri::State<'_, TelemetryStarted>) {
    if !started.0.swap(true, Ordering::SeqCst) {
        tauri::async_runtime::spawn(telemetry::stream_forever(app));
    }
}

pub fn run() {
    tauri::Builder::default()
        .plugin(tauri_plugin_single_instance::init(|app, _, _| desktop::show_main(app)))
        .plugin(tauri_plugin_autostart::Builder::new().app_name("REDLINE Sentinel").build())
        .plugin(tauri_plugin_dialog::init())
        .manage(TelemetryStarted::default())
        .manage(desktop::DesktopState::default())
        .manage(audio::AudioState::default())
        .setup(|app| {
            // Preview builds intentionally ship without update signing credentials.
            // Official release builds set this at compile time in GitHub Actions.
            if updater_enabled() {
                app.handle().plugin(tauri_plugin_updater::Builder::new().build())?;
            }
            if let Err(error) = desktop::setup(app) { eprintln!("Sentinel tray unavailable: {error}"); }
            Ok(())
        })
        .on_window_event(|window, event| {
            if window.label() == "main" {
                if let WindowEvent::CloseRequested { api, .. } = event {
                    if window.state::<desktop::DesktopState>().should_hide() && window.hide().is_ok() {
                        api.prevent_close();
                    } else {
                        window.app_handle().exit(0);
                    }
                }
            }
        })
        .invoke_handler(tauri::generate_handler![start_telemetry, updater_enabled, export::export_diagnostics, desktop::desktop_state, desktop::set_close_to_tray, desktop::set_tray_muted, desktop::startup_enabled, desktop::set_startup_enabled, audio::configure_live_audio, audio::suspend_live_audio, audio::native_demo_step, audio::native_audio_devices, audio::native_audio_play, audio::native_audio_stop, audio::native_audio_volume])
        .run(tauri::generate_context!())
        .expect("error running REDLINE Sentinel");
}
