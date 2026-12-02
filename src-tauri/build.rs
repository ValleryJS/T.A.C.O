fn main() {
    println!("cargo:rerun-if-env-changed=SENTINEL_ENABLE_UPDATER");
    let protoc = protoc_bin_vendored::protoc_bin_path().expect("vendored protoc");
    std::env::set_var("PROTOC", protoc);
    tonic_build::configure()
        .build_server(false)
        .compile_protos(&["proto/telemetry.proto"], &["proto"])
        .expect("compile telemetry schema");
    tauri_build::build();
}
