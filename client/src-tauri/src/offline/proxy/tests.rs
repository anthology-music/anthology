use super::*;

const SERVER: &str = "https://music.example.org";

fn answer(proxies: &[&str]) -> Answer {
    Ok(proxies.iter().map(ToString::to_string).collect())
}

fn own(proxy: Option<&str>) -> Settings {
    Settings::Own {
        proxy: proxy.map(str::to_owned),
    }
}

fn check(found: Settings, wanted: Settings) {
    assert!(
        found == wanted,
        "other settings than {}",
        match wanted {
            Settings::System => "the system's".to_owned(),
            Settings::Own { proxy } => format!("own with {proxy:?}"),
        }
    );
}

#[test]
fn a_loopback_address_that_only_goes_direct_keeps_the_system() {
    for server in [
        answer(&["http://proxy:3128"]),
        answer(&["direct://"]),
        Err(()),
    ] {
        let loopback = answer(&["direct://", "direct://"]);
        check(decide(&loopback, &server, None), Settings::System);
    }
}

#[test]
fn a_mixed_list_for_loopback_is_not_direct() {
    for loopback in [
        answer(&["direct://", "http://proxy:3128"]),
        answer(&["http://proxy:3128", "direct://"]),
    ] {
        check(
            decide(&loopback, &answer(&["http://proxy:3128"]), None),
            own(Some("http://proxy:3128")),
        );
    }
}

#[test]
fn the_first_entry_for_the_server_counts() {
    let loopback = answer(&["http://proxy:3128"]);
    let server = answer(&["http://first:1", "direct://"]);
    check(
        decide(&loopback, &server, None),
        own(Some("http://first:1")),
    );
    let server = answer(&["direct://", "http://second:2"]);
    check(decide(&loopback, &server, Some("http://old:1")), own(None));
}

#[test]
fn a_socks_proxy_is_passed_on() {
    let loopback = answer(&["socks://proxy:1080"]);
    for proxy in ["socks://proxy:1080", "socks5://user:word@proxy:1080"] {
        check(decide(&loopback, &answer(&[proxy]), None), own(Some(proxy)));
    }
}

#[test]
fn an_error_gives_settings_of_its_own_with_the_last_known_proxy() {
    let proxy = answer(&["http://proxy:3128"]);
    for (loopback, server) in [
        (Err(()), proxy.clone()),
        (answer(&[]), proxy.clone()),
        (proxy.clone(), Err(())),
        (proxy.clone(), answer(&[])),
    ] {
        check(decide(&loopback, &server, None), own(None));
        check(
            decide(&loopback, &server, Some("http://known:8080")),
            own(Some("http://known:8080")),
        );
    }
}

#[tokio::test]
async fn a_resolver_that_takes_too_long_counts_as_failed() {
    let deadline = Instant::now() + Duration::from_millis(50);
    let slow = within(deadline, || {
        std::thread::sleep(Duration::from_millis(500));
        answer(&["direct://"])
    })
    .await;
    assert_eq!(slow, Err(()));
    let fast = within(Instant::now() + RESOLVER, || answer(&["direct://"])).await;
    assert_eq!(fast, answer(&["direct://"]));
}

#[test]
fn only_what_differs_is_applied() {
    let mut engine = Engine::default();
    let direct = answer(&["direct://"]);
    let proxy = answer(&["http://proxy:3128"]);
    // The system's settings are there from the start.
    assert!(engine.change(SERVER, &direct, &Ok(Vec::new())).is_none());
    assert!(!engine.overrides());

    let settings = engine.change(SERVER, &proxy, &proxy).expect("a change");
    engine.applied = Some(settings);
    assert!(engine.overrides());
    assert!(engine.change(SERVER, &proxy, &proxy).is_none());
    // A resolver that fails later changes nothing: the proxy is still the one of this server.
    assert!(engine.change(SERVER, &Err(()), &Err(())).is_none());
    assert!(engine.change(SERVER, &proxy, &Err(())).is_none());
    // Another server has no known proxy.
    check(
        engine
            .change("https://other.example.org", &proxy, &Err(()))
            .expect("a change"),
        own(None),
    );
    // Back to the system once the loopback address goes direct again.
    check(
        engine
            .change(SERVER, &direct, &Ok(Vec::new()))
            .expect("a change"),
        Settings::System,
    );
}

#[test]
fn settings_that_failed_are_applied_again() {
    let mut engine = Engine {
        applied: None,
        ..Engine::default()
    };
    let direct = answer(&["direct://"]);
    assert!(engine.change(SERVER, &direct, &Ok(Vec::new())).is_some());
    assert!(engine.overrides());
}

#[test]
fn downloads_take_the_way_the_resolver_names_for_the_server() {
    for (found, route) in [
        (answer(&["direct://"]), Route::Direct),
        (
            answer(&["http://proxy:3128", "direct://"]),
            Route::Proxy("http://proxy:3128".into()),
        ),
        // The system's name for a SOCKS proxy, which the client does not know.
        (
            answer(&["socks://proxy:1080"]),
            Route::Proxy("socks5h://proxy:1080".into()),
        ),
        (answer(&[]), Route::Default),
        (Err(()), Route::Default),
    ] {
        assert!(route_of(&found) == route);
    }
}
