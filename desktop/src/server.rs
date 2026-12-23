//! The Python server as a child of this program: starting it, asking it things, stopping it.

use serde_json::Value;
use std::io::{BufRead, BufReader, Read, Write};
use std::net::TcpStream;
use std::path::Path;
use std::process::{Child, ChildStdin, Command, Stdio};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};
use tauri::Url;

#[derive(Default)]
struct Inside {
    child: Option<Child>,
    /// The server stops by itself when this closes, even if this program crashes.
    stdin: Option<ChildStdin>,
    secret: String,
    port: Option<u16>,
    error: String,
    /// Goes up with each start, so an old one ending can't be mistaken for the new.
    round: u32,
}

#[derive(Default, Clone)]
pub struct Server(Arc<Mutex<Inside>>);

/// Opens the management page without a password. Only this program and its child know it.
fn secret() -> String {
    let mut bytes = [0u8; 32];
    getrandom::fill(&mut bytes).expect("no random numbers");
    bytes.iter().map(|b| format!("{b:02x}")).collect()
}

impl Server {
    pub fn running(&self) -> bool {
        self.0.lock().unwrap().port.is_some()
    }

    /// Started, but not answering yet.
    pub fn starting(&self) -> bool {
        let me = self.0.lock().unwrap();
        me.child.is_some() && me.port.is_none()
    }

    pub fn error(&self) -> String {
        self.0.lock().unwrap().error.clone()
    }

    pub fn owns(&self, url: &Url) -> bool {
        let port = self.0.lock().unwrap().port;
        url.scheme() == "http" && url.host_str() == Some("127.0.0.1") && port.is_some() && url.port() == port
    }

    pub fn page(&self, view: &str) -> Option<Url> {
        let me = self.0.lock().unwrap();
        let view = if view.is_empty() { String::new() } else { format!("&{view}") };
        Url::parse(&format!("http://127.0.0.1:{}/#app={}{view}", me.port?, me.secret)).ok()
    }

    /// Starts it and waits until it answers. `tell` is called now and whenever it stops by itself.
    /// `about` is this program's version and how it was installed. `heard` gets whatever it says later.
    pub fn start(&self, program: &Path, folder: &Path, about: &[String], tell: impl Fn() + Send + 'static, heard: impl Fn(Value) + Send + 'static) {
        let mut me = self.0.lock().unwrap();
        if me.child.is_some() {
            return;
        }
        me.error.clear();
        me.round += 1;
        me.secret = secret();
        let round = me.round;
        let name = if cfg!(windows) { "quick-reply-server.exe" } else { "quick-reply-server" };
        let mut command = Command::new(program.join(name));
        command.arg("--desktop").arg(folder).args(about).stdin(Stdio::piped()).stdout(Stdio::piped()).stderr(Stdio::null());
        // An AppImage points these at its own libraries, which aren't for the server.
        for name in ["LD_LIBRARY_PATH", "PYTHONHOME", "PYTHONPATH"] {
            command.env_remove(name);
        }
        #[cfg(windows)]
        {
            use std::os::windows::process::CommandExt;
            command.creation_flags(0x0800_0000); // No console window.
        }
        let mut child = match command.spawn() {
            Ok(child) => child,
            Err(e) => {
                me.error = format!("Part of the app is missing. Install it again. ({e})");
                drop(me);
                return tell();
            }
        };
        let mut stdin = child.stdin.take().unwrap();
        let mut lines = BufReader::new(child.stdout.take().unwrap());
        let _ = writeln!(stdin, "{}", me.secret);
        me.stdin = Some(stdin);
        me.child = Some(child);
        drop(me);

        // The first line says where it is, or what's wrong.
        let mut first = String::new();
        while lines.read_line(&mut first).unwrap_or(0) > 0 && !first.starts_with('{') {
            first.clear();
        }
        let said: Value = serde_json::from_str(&first).unwrap_or(Value::Null);
        {
            let mut me = self.0.lock().unwrap();
            if me.round != round || me.child.is_none() {
                return; // Stopped while it was starting.
            }
            me.port = said["page"].as_u64().map(|p| p as u16);
            if me.port.is_none() {
                me.error = said["error"].as_str().unwrap_or("Quick Reply couldn't start. Try again.").to_string();
                me.stdin = None;
                if let Some(mut child) = me.child.take() {
                    let _ = child.wait();
                }
            }
        }
        tell();
        if !self.running() {
            return;
        }

        let me = self.clone();
        std::thread::spawn(move || {
            let mut rest = String::new();
            while lines.read_line(&mut rest).unwrap_or(0) > 0 {
                if let Ok(what) = serde_json::from_str::<Value>(&rest) {
                    heard(what); // Never about messages.
                }
                rest.clear();
            }
            let mut inside = me.0.lock().unwrap();
            if inside.round == round && inside.child.is_some() {
                inside.port = None;
                inside.stdin = None;
                inside.error = "Quick Reply stopped unexpectedly.".into();
                if let Some(mut child) = inside.child.take() {
                    let _ = child.wait();
                }
                drop(inside);
                tell();
            }
        });
    }

    pub fn stop(&self) {
        let mut me = self.0.lock().unwrap();
        me.port = None;
        me.stdin = None;
        let Some(mut child) = me.child.take() else { return };
        drop(me);
        let until = Instant::now() + Duration::from_secs(2);
        while Instant::now() < until {
            if let Ok(Some(_)) = child.try_wait() {
                return;
            }
            std::thread::sleep(Duration::from_millis(20));
        }
        let _ = child.kill();
        let _ = child.wait();
    }

    /// Does what one of the management page's buttons does.
    pub fn ask(&self, action: &str, fields: Value) -> Result<Value, String> {
        let (port, secret) = {
            let me = self.0.lock().unwrap();
            (me.port.ok_or("Quick Reply is paused.")?, me.secret.clone())
        };
        let broken = |_| "Quick Reply isn't answering.".to_string();
        let mut line = TcpStream::connect(("127.0.0.1", port)).map_err(broken)?;
        line.set_read_timeout(Some(Duration::from_secs(30))).map_err(broken)?;
        let fields = fields.to_string();
        let request = format!(
            "POST /api/{action} HTTP/1.0\r\nHost: 127.0.0.1:{port}\r\nX-Quick-Reply: 1\r\nX-Quick-Reply-App: {secret}\r\nContent-Length: {}\r\n\r\n{fields}",
            fields.len()
        );
        line.write_all(request.as_bytes()).map_err(broken)?;
        let mut answer = String::new();
        line.read_to_string(&mut answer).map_err(broken)?;
        let (head, body) = answer.split_once("\r\n\r\n").ok_or("Quick Reply isn't answering.")?;
        let body: Value = serde_json::from_str(body).map_err(|e| e.to_string())?;
        if head.split(' ').nth(1) == Some("200") {
            Ok(body)
        } else {
            Err(body["error"].as_str().unwrap_or("That didn't work.").to_string())
        }
    }
}
