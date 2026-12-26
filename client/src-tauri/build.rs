fn main() {
    // The commands of the app; a capability has to allow each of them (capabilities/).
    const COMMANDS: &[&str] = &[
        "check_server",
        "server_get",
        "server_set",
        "device_info",
        "secret_get",
        "secret_set",
        "secret_delete",
        "save_url",
        "save_bytes",
        "web_data_clear",
        "tray_state",
        "window_hide",
        "window_show",
        "app_quit",
        "link_take",
        "update_state",
        "update_download",
        "update_install",
        "offline_address",
        "offline_refresh",
        "offline_list",
        "offline_download",
        "offline_cancel",
        "offline_remove",
        "offline_free_space",
        "offline_clear",
        "offline_account_list_get",
        "offline_account_list_set",
        "offline_other_lists_remove",
        "offline_outbox_get",
        "offline_outbox_set",
    ];
    tauri_build::try_build(
        tauri_build::Attributes::new()
            .app_manifest(tauri_build::AppManifest::new().commands(COMMANDS)),
    )
    .expect("failed to run the build script of Tauri");
}
