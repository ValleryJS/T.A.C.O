use serde::Serialize;
use tauri::{AppHandle, Emitter};
use tokio::time::{sleep, Duration};

pub mod proto { tonic::include_proto!("sc.game.telemetry.v1"); }
use proto::game_telemetry_service_client::GameTelemetryServiceClient;
use proto::{TelemetryStreamRequest, TelemetryStreamResponse};

#[derive(Clone, Debug, Default, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct ShipState {
    #[serde(skip_serializing_if = "Option::is_none")]
    pub name: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub manufacturer: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub speed: Option<f32>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub is_landed: Option<bool>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub landing_gear: Option<&'static str>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub power_on: Option<bool>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub shields: Option<f32>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub hull: Option<f32>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub hydrogen: Option<f32>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub quantum_fuel: Option<f32>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub master_mode: Option<&'static str>,
    pub timestamp: u128,
}

fn now_ms() -> u128 {
    std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH)
        .unwrap_or_default().as_millis()
}

// Do not assume scalar units from the protobuf alone. Known fractional values
// are converted to percentages; unexpected values are omitted from alerts.
fn percent(v: f32) -> Option<f32> {
    if !v.is_finite() || !(0.0..=1.0).contains(&v) { None } else { Some(v * 100.0) }
}

pub fn normalize(frame: TelemetryStreamResponse) -> Option<ShipState> {
    let vehicle = frame.vehicle?.state?;
    let flight = vehicle.flight;
    let instruments = flight.as_ref().and_then(|f| f.instruments.as_ref());
    let state = flight.as_ref().and_then(|f| f.state.as_ref());
    Some(ShipState {
        name: (!vehicle.name.is_empty()).then_some(vehicle.name),
        manufacturer: (!vehicle.manufacturer.is_empty()).then_some(vehicle.manufacturer),
        speed: instruments.and_then(|i| i.speed).filter(|v| v.is_finite() && *v >= 0.0),
        is_landed: state.and_then(|s| s.is_landed),
        landing_gear: state.and_then(|s| s.gear).and_then(|v| match v { 1 => Some("retracted"), 2 | 4 => Some("moving"), 3 => Some("deployed"), _ => None }),
        power_on: vehicle.power.and_then(|p| p.powerplants),
        shields: vehicle.shields.and_then(|s| s.level).and_then(percent),
        hull: vehicle.health.and_then(percent),
        hydrogen: instruments.and_then(|i| i.hydrogen_fuel).and_then(percent),
        quantum_fuel: instruments.and_then(|i| i.quantum_fuel).and_then(percent),
        master_mode: vehicle.master_mode.and_then(|m| match m.mode { 1 => Some("NAV"), 2 => Some("SCM"), 3 => Some("STEALTH"), _ => None }),
        timestamp: now_ms(),
    })
}

pub async fn stream_forever(app: AppHandle) {
    loop {
        let _ = app.emit("sentinel://connection", "connecting");
        let _ = app.emit("sentinel://diagnostic", "Connecting to local telemetry endpoint");
        let connection = tonic::transport::Endpoint::from_static("http://127.0.0.1:2942")
            .connect_timeout(Duration::from_secs(2))
            .connect().await;
        match connection {
            Ok(channel) => {
                let mut client = GameTelemetryServiceClient::new(channel);
                match tokio::time::timeout(Duration::from_secs(8), client.telemetry_stream(TelemetryStreamRequest {})).await {
                    Ok(Ok(response)) => {
                        let _ = app.emit("sentinel://connection", "connected");
                        let _ = app.emit("sentinel://diagnostic", "Telemetry stream opened; awaiting frames");
                        let mut stream = response.into_inner();
                        loop {
                            match tokio::time::timeout(Duration::from_secs(10), stream.message()).await {
                                Ok(Ok(Some(frame))) => match normalize(frame) {
                                    Some(state) => { let _ = app.emit("sentinel://telemetry", state); }
                                    None => { let _ = app.emit("sentinel://no-vessel", ()); }
                                },
                                Ok(Ok(None)) => { let _ = app.emit("sentinel://diagnostic", "Telemetry stream ended"); break; }
                                Ok(Err(status)) => { let _ = app.emit("sentinel://diagnostic", format!("Stream error: {:?}", status.code())); break; }
                                Err(_) => { let _ = app.emit("sentinel://diagnostic", "No frames for 10 seconds; reconnecting"); break; }
                            }
                        }
                    }
                    Ok(Err(status)) => { let _ = app.emit("sentinel://diagnostic", format!("Stream request failed: {:?}", status.code())); }
                    Err(_) => { let _ = app.emit("sentinel://diagnostic", "Stream request timed out"); }
                }
            }
            Err(_) => { let _ = app.emit("sentinel://diagnostic", "Local telemetry endpoint unavailable"); }
        }
        let _ = app.emit("sentinel://connection", "disconnected");
        sleep(Duration::from_secs(3)).await;
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn no_vehicle_is_not_a_zero_health_ship() {
        assert!(normalize(TelemetryStreamResponse { vehicle: None }).is_none());
    }
    #[test]
    fn absent_fields_are_omitted() {
        let frame = TelemetryStreamResponse { vehicle: Some(proto::VehicleFrame { state: Some(proto::VehicleState::default()) }) };
        let state = normalize(frame).unwrap();
        assert!(state.hull.is_none());
        assert!(state.power_on.is_none());
        let json = serde_json::to_value(state).unwrap();
        assert!(json.get("hull").is_none());
    }
    #[test]
    fn unexpected_fuel_units_are_not_announced() {
        assert_eq!(percent(25.0), None);
        assert_eq!(percent(0.25), Some(25.0));
    }
}
