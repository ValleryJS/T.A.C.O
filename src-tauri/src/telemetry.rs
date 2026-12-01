use serde::Serialize;
use tauri::{AppHandle, Emitter};
use tokio::time::{sleep, Duration};

pub mod proto { tonic::include_proto!("sc.game.telemetry.v1"); }
use proto::game_telemetry_service_client::GameTelemetryServiceClient;
use proto::{TelemetryStreamRequest, TelemetryStreamResponse};

#[derive(Clone, Debug, Default, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct ShipState {
    pub name: Option<String>,
    pub manufacturer: Option<String>,
    pub speed: Option<f32>,
    pub is_landed: Option<bool>,
    pub landing_gear: Option<&'static str>,
    pub power_on: Option<bool>,
    pub shields: Option<f32>,
    pub hull: Option<f32>,
    pub hydrogen: Option<f32>,
    pub quantum_fuel: Option<f32>,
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
        speed: instruments.and_then(|i| i.speed.is_finite().then_some(i.speed)),
        is_landed: state.map(|s| s.is_landed),
        landing_gear: state.and_then(|s| s.gear).and_then(|v| match v { 1 => Some("retracted"), 2 | 4 => Some("moving"), 3 => Some("deployed"), _ => None }),
        power_on: vehicle.power.map(|p| p.powerplants),
        shields: vehicle.shields.and_then(|s| percent(s.level)),
        hull: percent(vehicle.health),
        hydrogen: instruments.and_then(|i| percent(i.hydrogen_fuel)),
        quantum_fuel: instruments.and_then(|i| percent(i.quantum_fuel)),
        master_mode: vehicle.master_mode.and_then(|m| match m.mode { 1 => Some("NAV"), 2 => Some("SCM"), 3 => Some("STEALTH"), _ => None }),
        timestamp: now_ms(),
    })
}

pub async fn stream_forever(app: AppHandle) {
    loop {
        let _ = app.emit("sentinel://connection", "connecting");
        let connection = tonic::transport::Endpoint::from_static("http://127.0.0.1:2942")
            .connect_timeout(Duration::from_secs(2))
            .connect().await;
        match connection {
            Ok(channel) => {
                let mut client = GameTelemetryServiceClient::new(channel);
                match client.telemetry_stream(TelemetryStreamRequest {}).await {
                    Ok(response) => {
                        let _ = app.emit("sentinel://connection", "connected");
                        let mut stream = response.into_inner();
                        loop {
                            match stream.message().await {
                                Ok(Some(frame)) => if let Some(state) = normalize(frame) { let _ = app.emit("sentinel://telemetry", state); },
                                _ => break,
                            }
                        }
                    }
                    Err(_) => {}
                }
            }
            Err(_) => {}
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
    fn unexpected_fuel_units_are_not_announced() {
        assert_eq!(percent(25.0), None);
        assert_eq!(percent(0.25), Some(25.0));
    }
}
