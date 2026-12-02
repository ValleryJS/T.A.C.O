use serde::Serialize;
use tauri::{AppHandle, Emitter, Manager};
use std::time::Instant;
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
    pub class_name: Option<String>,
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
    #[serde(skip_serializing_if = "Option::is_none")]
    pub vtol: Option<&'static str>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub boost_critical: Option<bool>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub boost_reserve: Option<f32>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub cooling_warning: Option<bool>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub proximity_warning: Option<bool>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub radar_altitude: Option<f32>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub vertical_speed: Option<f32>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub atmospheric_density: Option<f32>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub radar_annunciator: Option<i32>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub missile_annunciator: Option<i32>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub hit_annunciator: Option<i32>,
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

fn deployment(v:i32)->Option<&'static str>{match v{1=>Some("retracted"),2|4=>Some("moving"),3=>Some("deployed"),_=>None}}
fn warning(v:i32)->Option<bool>{match v{1=>Some(false),3..=6=>Some(true),_=>None}}
fn finite_instrument(v:f32)->Option<f32>{(v.is_finite()&&v.abs()<1e9).then_some(v)}
fn left_seat(frame:&TelemetryStreamResponse)->bool{
    frame.events.as_ref().is_some_and(|e|e.events.iter().any(|e|matches!(e.r#type,2|4|5|6))) ||
    frame.actor.as_ref().and_then(|a|a.state.as_ref()).is_some_and(|s|matches!(s.locomotion,1|2))
}
pub fn normalize(frame: TelemetryStreamResponse) -> Option<ShipState> {
    let vehicle = frame.vehicle?.state?;
    let flight = vehicle.flight;
    let instruments = flight.as_ref().and_then(|f| f.instruments.as_ref());
    let state = flight.as_ref().and_then(|f| f.state.as_ref());
    Some(ShipState {
        name: (!vehicle.name.is_empty()).then_some(vehicle.name),
        class_name: (!vehicle.class_name.is_empty()).then_some(vehicle.class_name),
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
        vtol: state.and_then(|s|s.vtol).and_then(deployment),
        boost_critical: instruments.and_then(|i|i.boost.as_ref()).and_then(|b|b.critical),
        boost_reserve: instruments.and_then(|i|i.boost.as_ref()).and_then(|b|b.reserves).and_then(percent),
        cooling_warning: vehicle.annunciators.as_ref().and_then(|a|warning(a.cool)),
        proximity_warning: vehicle.annunciators.as_ref().and_then(|a|warning(a.prox)),
        radar_altitude: instruments.and_then(|i|i.radar_altitude).and_then(finite_instrument).filter(|v|*v>=0.0),
        vertical_speed: instruments.and_then(|i|i.vertical_speed_indicator).and_then(finite_instrument),
        atmospheric_density: instruments.and_then(|i|i.atmospheric_density).and_then(finite_instrument).filter(|v|*v>=0.0),
        radar_annunciator: vehicle.annunciators.as_ref().map(|a|a.radr).filter(|v|(1..=6).contains(v)),
        missile_annunciator: vehicle.annunciators.as_ref().map(|a|a.misl).filter(|v|(1..=6).contains(v)),
        hit_annunciator: vehicle.annunciators.as_ref().map(|a|a.hit).filter(|v|(1..=6).contains(v)),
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
                        let mut last_vessel:Option<Instant>=None;
                        loop {
                            match tokio::time::timeout(Duration::from_secs(10), stream.message()).await {
                                Ok(Ok(Some(frame))) => {
                                    let explicit_leave=left_seat(&frame);
                                    let explicit_empty=frame.vehicle.as_ref().is_some_and(|v|v.state.is_none());
                                    if explicit_leave||explicit_empty {
                                        if last_vessel.take().is_some() {
                                            app.state::<crate::audio::AudioState>().reset_live();
                                            let _=app.emit("sentinel://no-vessel",());
                                        }
                                    } else if let Some(state)=normalize(frame) {
                                        last_vessel=Some(Instant::now());
                                        app.state::<crate::audio::AudioState>().observe(state.clone());
                                        let _=app.emit("sentinel://telemetry",state);
                                    } else if last_vessel.is_some_and(|t|t.elapsed()>Duration::from_secs(3)) {
                                        last_vessel=None;
                                        app.state::<crate::audio::AudioState>().reset_live();
                                        let _=app.emit("sentinel://no-vessel",());
                                    }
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
        app.state::<crate::audio::AudioState>().reset_live();
        let _ = app.emit("sentinel://connection", "disconnected");
        sleep(Duration::from_secs(3)).await;
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn no_vehicle_is_not_a_zero_health_ship() {
        assert!(normalize(TelemetryStreamResponse { vehicle: None, ..Default::default() }).is_none());
    }
    #[test]
    fn absent_fields_are_omitted() {
        let frame = TelemetryStreamResponse { vehicle: Some(proto::VehicleFrame { state: Some(proto::VehicleState::default()) }), ..Default::default() };
        let state = normalize(frame).unwrap();
        assert!(state.hull.is_none());
        assert!(state.power_on.is_none());
        let json = serde_json::to_value(state).unwrap();
        assert!(json.get("hull").is_none());
    }
    #[test]
    fn unrelated_messages_are_not_explicit_seat_exits() {
        let f=TelemetryStreamResponse::default();assert!(!left_seat(&f));
        let f=TelemetryStreamResponse{events:Some(proto::EventsFrame{events:vec![proto::GameEvent{r#type:4}]}),..Default::default()};
        assert!(left_seat(&f));
    }
    #[test]
    fn warning_values_are_explicit_and_never_treated_as_threat_detection() {
        assert_eq!(warning(0),None);assert_eq!(warning(1),Some(false));assert_eq!(warning(6),Some(true));
        let f=TelemetryStreamResponse{vehicle:Some(proto::VehicleFrame{state:Some(proto::VehicleState{
            annunciators:Some(proto::VehicleAnnunciator{radr:5,misl:4,hit:3,..Default::default()}),..Default::default()
        })}),..Default::default()};
        let state=normalize(f).unwrap();assert_eq!(state.radar_annunciator,Some(5));assert_eq!(state.missile_annunciator,Some(4));assert_eq!(state.hit_annunciator,Some(3));
    }
    #[test]
    fn unexpected_fuel_units_are_not_announced() {
        assert_eq!(percent(25.0), None);
        assert_eq!(percent(0.25), Some(25.0));
    }
}
