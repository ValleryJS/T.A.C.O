use crate::telemetry::ShipState;
pub fn frame(index:usize)->ShipState{
    let mut f=ShipState{
        name:Some("ANVIL F7C HORNET / TEST".into()),manufacturer:Some("ANVIL".into()),power_on:Some(true),
        is_landed:Some(true),landing_gear:Some("deployed"),speed:Some(0.0),shields:Some(100.0),hull:Some(100.0),
        hydrogen:Some(83.0),quantum_fuel:Some(80.0),master_mode:Some("NAV"),vtol:Some("retracted"),
        boost_critical:Some(false),boost_reserve:Some(100.0),cooling_warning:Some(false),proximity_warning:Some(false),
        ..Default::default()
    };
    if (1..=5).contains(&index){f.is_landed=Some(false);f.landing_gear=Some("retracted");f.speed=Some(180.0);}
    if (2..=5).contains(&index){f.hydrogen=Some(24.0);f.quantum_fuel=Some(24.0);f.speed=Some(720.0);}
    if (3..=5).contains(&index){f.shields=Some(24.0);f.master_mode=Some("SCM");f.vtol=Some("deployed");}
    if (4..=5).contains(&index){f.shields=Some(8.0);f.hull=Some(68.0);f.cooling_warning=Some(true);f.boost_critical=Some(true);f.boost_reserve=Some(8.0);}
    if index==5{f.hull=Some(9.0);f.shields=Some(0.0);f.hydrogen=Some(8.0);f.quantum_fuel=Some(8.0);f.proximity_warning=Some(true);}
    f.timestamp=std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).unwrap_or_default().as_millis();f
}
#[cfg(test)]
mod tests{
    #[test]fn demo_returns_complete_initial_and_recovery_frames(){assert_eq!(super::frame(0).hull,Some(100.0));assert_eq!(super::frame(5).hull,Some(9.0));assert_eq!(super::frame(6).hull,Some(100.0));}
}
