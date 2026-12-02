use serde_json::Value;
use tauri::AppHandle;
use tauri_plugin_dialog::DialogExt;

const MAX_BYTES: usize = 8 * 1024 * 1024;

fn validate_export(kind: &str, data: &str) -> Result<&'static str, String> {
    if data.len() > MAX_BYTES { return Err("Export exceeds 8 MiB".into()); }
    let value: Value = serde_json::from_str(data).map_err(|_| "Invalid export JSON")?;
    let (format, filename) = match kind {
        "recording" => ("sentinel-telemetry", "sentinel-telemetry.json"),
        "coverage" => ("sentinel-field-coverage", "sentinel-field-coverage.json"),
        _ => return Err("Unknown export kind".into()),
    };
    if value.get("format").and_then(Value::as_str) != Some(format)
        || value.get("version").and_then(Value::as_u64) != Some(1) {
        return Err("Unsupported export format".into());
    }
    if kind == "recording" && !value.get("samples").and_then(Value::as_array).is_some_and(|s| !s.is_empty() && s.len() <= 18000) {
        return Err("Invalid recording sample count".into());
    }
    if kind == "coverage" && (!value.get("fields").is_some_and(Value::is_object) || value.get("frames").and_then(Value::as_u64).is_none()) {
        return Err("Invalid coverage report".into());
    }
    Ok(filename)
}

#[tauri::command]
pub async fn export_diagnostics(app: AppHandle, kind: String, data: String) -> Result<bool, String> {
    let filename = validate_export(&kind, &data)?;
    // Only the native save dialog can choose the destination. No frontend paths.
    let result = tauri::async_runtime::spawn_blocking(move || {
        let selection = app.dialog().file().add_filter("JSON", &["json"]).set_file_name(filename).blocking_save_file();
        let Some(selection) = selection else { return Ok(false); };
        let path = selection.into_path().map_err(|e| e.to_string())?;
        if !path.extension().and_then(|v| v.to_str()).is_some_and(|v| v.eq_ignore_ascii_case("json")) {
            return Err("Choose a filename ending in .json".into());
        }
        std::fs::write(path, data).map_err(|e| format!("Could not save export: {e}"))?;
        Ok(true)
    }).await.map_err(|e| e.to_string())?;
    result
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test] fn rejects_unrecognized_or_empty_exports() {
        assert!(validate_export("other", "{}").is_err());
        assert!(validate_export("recording", r#"{"format":"sentinel-telemetry","version":1,"samples":[]}"#).is_err());
        assert!(validate_export("coverage", r#"{"format":"sentinel-field-coverage","version":1,"frames":2,"fields":{}}"#).is_ok());
    }
}
