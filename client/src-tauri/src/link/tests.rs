use std::process::Command;

use super::*;

const CODE: &str = "Zm9vYmFy_secret-CODE";

fn link(server: &str, code: &str) -> ConnectLink {
    ConnectLink {
        server: server.into(),
        code: code.into(),
    }
}

#[test]
fn reads_an_address_and_a_code() {
    for (text, server) in [
        (
            "anthology://connect?server=https%3A%2F%2Fmusic.example.org&code=abc",
            "https://music.example.org",
        ),
        // Unencoded, with the slash some systems add, and in the other order.
        (
            "anthology://connect/?code=abc&server=http://192.0.2.7:8400",
            "http://192.0.2.7:8400",
        ),
        (
            "ANTHOLOGY://connect?server=https://Music.Example.org:443/&code=abc",
            "https://music.example.org",
        ),
        (
            "anthology://connect?server=http%3A%2F%2F%5B%3A%3A1%5D%3A8400&code=abc",
            "http://[::1]:8400",
        ),
        // A look-alike name is shown as what it is.
        (
            "anthology://connect?server=https://m%C3%BCsic.example.org&code=abc",
            "https://xn--msic-0ra.example.org",
        ),
    ] {
        assert_eq!(parse(text), Some(link(server, "abc")), "{text}");
    }
    let longest = "c".repeat(LONGEST_CODE);
    let text = format!("anthology://connect?server=https://a.test&code={longest}");
    assert!(parse(&text).is_some());
}

#[test]
fn refuses_everything_else() {
    let server = "server=https://a.test";
    let long_code = "c".repeat(LONGEST_CODE + 1);
    let long_server = format!("https://{}.test", "a".repeat(LONGEST_LINK));
    let mut texts = vec![
        String::new(),
        "anthology:".into(),
        "anthology://connect".into(),
        "anthology:connect?server=https://a.test&code=abc".into(),
        format!("anthology://connect?{server}"),
        "anthology://connect?code=abc".into(),
        format!("anthology://connect?{server}&code="),
        "anthology://connect?server=&code=abc".into(),
        format!("anthology://connect?{server}&code=abc&code=abc"),
        format!("anthology://connect?{server}&{server}&code=abc"),
        format!("anthology://connect?{server}&code=abc&extra=1"),
        format!("anthology://connect?{server}&code=abc#part"),
        format!("anthology://connect?{server}&code=a%20b"),
        format!("anthology://connect?{server}&code=a%2Fb"),
        format!("anthology://connect?{server}&code=a+b"),
        format!("anthology://connect?{server}&code={long_code}"),
        format!("anthology://connect?server={long_server}&code=abc"),
        format!("anthology://other?{server}&code=abc"),
        format!("anthology://connect/path?{server}&code=abc"),
        format!("anthology://connect:80?{server}&code=abc"),
        format!("anthology://user@connect?{server}&code=abc"),
        format!("https://connect?{server}&code=abc"),
        format!(" anthology://connect?{server}&code=abc"),
        format!("anthology://connect?{server}&code=abc\n"),
        format!("anthology://connect?{server}&co\tde=abc"),
        "anthology://connect?Server=https://a.test&code=abc".into(),
    ];
    for address in [
        "a.test",
        "//a.test",
        "ftp://a.test",
        "file:///etc/passwd",
        "javascript://a.test",
        "anthology://connect",
        "https://",
        "https://user@a.test",
        "https://user:password@a.test",
        "https://a.test/path",
        "https://a.test%3Fquery",
        "https://a.test%23part",
        "https://a.test%5Cpath",
        "%20https://a.test",
        "https://a.test%0A",
        "https://a%20b.test",
    ] {
        texts.push(format!("anthology://connect?server={address}&code=abc"));
    }
    for text in texts {
        assert_eq!(parse(&text), None, "{text:?}");
    }
}

#[test]
fn a_start_carries_a_link_only_as_its_one_argument() {
    let text = "anthology://connect?server=https://a.test&code=abc";
    let read = |arguments: &[&str]| from_arguments(arguments.iter().map(OsString::from));
    assert!(read(&["anthology", text]).is_some());
    assert_eq!(read(&["anthology"]), None);
    assert_eq!(read(&[]), None);
    assert_eq!(read(&["anthology", "--flag", text]), None);
    assert_eq!(read(&["anthology", text, "more"]), None);
    // The first argument is the program.
    assert_eq!(read(&[text]), None);
}

#[test]
fn a_link_is_taken_once_and_the_last_one_counts() {
    let pending = Pending::default();
    assert_eq!(pending.take(), None);
    pending.put(link("https://a.test", "first"));
    pending.put(link("https://b.test", "second"));
    assert_eq!(pending.take(), Some(link("https://b.test", "second")));
    assert_eq!(pending.take(), None);
}

/// Runs the reading of links, good and bad, in a process of its own and looks at all it wrote.
#[test]
fn nothing_of_a_link_is_written_anywhere() {
    const CHILD: &str = "ANTHOLOGY_TEST_LINK_OUTPUT";
    const NAME: &str = "link::tests::nothing_of_a_link_is_written_anywhere";
    if std::env::var_os(CHILD).is_some() {
        for text in [
            format!("anthology://connect?server=https://secret.example.org&code={CODE}"),
            format!("anthology://connect?server=https://secret.example.org/path&code={CODE}"),
            format!("anthology://connect?server=https://secret.example.org&code={CODE}&x=1"),
        ] {
            let arguments = ["anthology".into(), OsString::from(text)];
            if let Some(link) = from_arguments(arguments) {
                let pending = Pending::default();
                pending.put(link);
                println!("received {:?}", pending.take());
            }
        }
        return;
    }
    let output = Command::new(std::env::current_exe().unwrap())
        .args(["--exact", NAME, "--nocapture"])
        .env(CHILD, "1")
        .output()
        .unwrap();
    let written = [output.stdout, output.stderr].concat();
    let written = String::from_utf8_lossy(&written);
    assert!(output.status.success(), "{written}");
    // The child ran the code, and only its own line says that a link came.
    assert_eq!(
        written.matches("received Some(ConnectLink { .. })").count(),
        1
    );
    assert!(!written.contains(CODE) && !written.contains("secret.example"));
}

/// The table that the Android app's reader of links runs too.
#[test]
fn follows_the_cases_shared_with_the_android_app() {
    let table: serde_json::Value =
        serde_json::from_str(include_str!("../../../shared/connect-link-cases.json")).unwrap();
    let text = |value: &serde_json::Value| value.as_str().unwrap().to_owned();
    for case in table["reads"].as_array().unwrap() {
        let expected = link(&text(&case["server"]), &text(&case["code"]));
        let given = text(&case["link"]);
        assert_eq!(parse(&given), Some(expected), "{given}");
    }
    for case in table["refuses"].as_array().unwrap() {
        assert_eq!(parse(&text(case)), None, "{case}");
    }
}
