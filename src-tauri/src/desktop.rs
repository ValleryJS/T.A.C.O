use serde::Serialize;
use std::sync::atomic::{AtomicBool, Ordering};
use tauri::{
    menu::{Menu, MenuItem},
    tray::{MouseButton, MouseButtonState, TrayIconBuilder, TrayIconEvent},
    App, AppHandle, Emitter, Manager, State,
};
use tauri_plugin_autostart::ManagerExt;

#[derive(Default)]
pub struct DesktopState {
    available: AtomicBool,
    close_to_tray: AtomicBool,
    muted: AtomicBool,
}

#[derive(Clone, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct DesktopSnapshot {
    tray_available: bool,
    close_to_tray: bool,
    tray_muted: bool,
}

impl DesktopState {
    fn snapshot(&self) -> DesktopSnapshot {
        DesktopSnapshot {
            tray_available: self.available.load(Ordering::SeqCst),
            close_to_tray: self.close_to_tray.load(Ordering::SeqCst),
            tray_muted: self.muted.load(Ordering::SeqCst),
        }
    }

    pub fn should_hide(&self) -> bool {
        self.available.load(Ordering::SeqCst) && self.close_to_tray.load(Ordering::SeqCst)
    }
}

pub fn show_main(app: &AppHandle) {
    if let Some(window) = app.get_webview_window("main") {
        let _ = window.show();
        let _ = window.unminimize();
        let _ = window.set_focus();
    }
}

fn change_mute(app: &AppHandle, muted: bool) -> DesktopSnapshot {
    let state = app.state::<DesktopState>();
    state.muted.store(muted, Ordering::SeqCst);
    app.state::<crate::audio::AudioState>().mute(muted);
    if let Some(tray) = app.tray_by_id("sentinel") {
        let _ = tray.set_tooltip(Some(if muted { "REDLINE Sentinel - temporarily muted" } else { "REDLINE Sentinel - ready" }));
    }
    let snapshot = state.snapshot();
    let _ = app.emit("sentinel://desktop", snapshot.clone());
    snapshot
}

pub fn setup(app: &App) -> Result<(), Box<dyn std::error::Error>> {
    let open = MenuItem::with_id(app, "open", "Open Sentinel", true, None::<&str>)?;
    let mute = MenuItem::with_id(app, "mute", "Mute announcements", true, None::<&str>)?;
    let resume = MenuItem::with_id(app, "resume", "Resume announcements", true, None::<&str>)?;
    let quit = MenuItem::with_id(app, "quit", "Quit Sentinel", true, None::<&str>)?;
    let menu = Menu::with_items(app, &[&open, &mute, &resume, &quit])?;
    let mut builder = TrayIconBuilder::with_id("sentinel")
        .tooltip("REDLINE Sentinel")
        .menu(&menu)
        .show_menu_on_left_click(false)
        .on_menu_event(|app, event| match event.id.as_ref() {
            "open" => show_main(app),
            "mute" => { change_mute(app, true); }
            "resume" => { change_mute(app, false); }
            "quit" => app.exit(0),
            _ => {}
        })
        .on_tray_icon_event(|tray, event| {
            if let TrayIconEvent::Click { button: MouseButton::Left, button_state: MouseButtonState::Up, .. } = event {
                show_main(tray.app_handle());
            }
        });
    if let Some(icon) = app.default_window_icon() {
        builder = builder.icon(icon.clone());
    } else {
        return Err("Default window icon unavailable".into());
    }
    let _tray = builder.build(app)?;
    app.state::<DesktopState>().available.store(true, Ordering::SeqCst);
    Ok(())
}

#[tauri::command]
pub fn desktop_state(state: State<'_, DesktopState>) -> DesktopSnapshot { state.snapshot() }

#[tauri::command]
pub fn set_close_to_tray(enabled: bool, state: State<'_, DesktopState>) -> Result<DesktopSnapshot, String> {
    if enabled && !state.available.load(Ordering::SeqCst) {
        return Err("System tray unavailable".into());
    }
    state.close_to_tray.store(enabled, Ordering::SeqCst);
    Ok(state.snapshot())
}

#[tauri::command]
pub fn set_tray_muted(app: AppHandle, muted: bool) -> DesktopSnapshot { change_mute(&app, muted) }

#[tauri::command]
pub fn startup_enabled(app: AppHandle) -> Result<bool, String> {
    app.autolaunch().is_enabled().map_err(|e| e.to_string())
}

#[tauri::command]
pub fn set_startup_enabled(app: AppHandle, enabled: bool) -> Result<bool, String> {
    if enabled && cfg!(debug_assertions) {
        return Err("Enable Windows startup from an installed release, not a development build".into());
    }
    let manager = app.autolaunch();
    (if enabled { manager.enable() } else { manager.disable() }).map_err(|e| e.to_string())?;
    manager.is_enabled().map_err(|e| e.to_string())
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn closing_never_hides_without_an_available_tray() {
        let state = DesktopState::default();
        assert!(!state.should_hide());
        state.close_to_tray.store(true, Ordering::SeqCst);
        assert!(!state.should_hide());
        state.available.store(true, Ordering::SeqCst);
        assert!(state.should_hide());
        state.close_to_tray.store(false, Ordering::SeqCst);
        assert!(!state.should_hide());
    }
    #[test]
    fn temporary_mute_defaults_to_false() {
        assert!(!DesktopState::default().snapshot().tray_muted);
    }
}
