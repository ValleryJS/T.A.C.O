mod telemetry;
use std::sync::atomic::{AtomicBool, Ordering};
use tauri::Manager;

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
        .manage(TelemetryStarted::default())
        .invoke_handler(tauri::generate_handler![start_telemetry])
        .run(tauri::generate_context!())
        .expect("error running REDLINE Sentinel");
}
