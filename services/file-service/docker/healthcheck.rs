//! Container HEALTHCHECK probe for the distroless runtime image (no shell or curl).
//! Equivalent to `curl -f http://localhost:8082/health`: exits 0 on an HTTP status
//! below 400, 1 otherwise or on any connection error.

use std::io::{Read, Write};
use std::net::{TcpStream, ToSocketAddrs};
use std::process::ExitCode;
use std::time::Duration;

const TIMEOUT: Duration = Duration::from_secs(3);

fn probe() -> Result<u16, String> {
    let addrs = ("localhost", 8082)
        .to_socket_addrs()
        .map_err(|e| e.to_string())?;
    let mut last_err = String::from("no address for localhost");
    for addr in addrs {
        match TcpStream::connect_timeout(&addr, TIMEOUT) {
            Ok(mut stream) => {
                stream
                    .set_read_timeout(Some(TIMEOUT))
                    .map_err(|e| e.to_string())?;
                stream
                    .write_all(
                        b"GET /health HTTP/1.1\r\nHost: localhost:8082\r\nConnection: close\r\n\r\n",
                    )
                    .map_err(|e| e.to_string())?;
                let mut buf = [0u8; 64];
                let n = stream.read(&mut buf).map_err(|e| e.to_string())?;
                let line = String::from_utf8_lossy(&buf[..n]);
                return line
                    .split_whitespace()
                    .nth(1)
                    .and_then(|code| code.parse().ok())
                    .ok_or_else(|| format!("bad response: {line:?}"));
            }
            Err(e) => last_err = e.to_string(),
        }
    }
    Err(last_err)
}

fn main() -> ExitCode {
    match probe() {
        Ok(code) if code < 400 => ExitCode::SUCCESS,
        Ok(code) => {
            eprintln!("healthcheck: HTTP {code}");
            ExitCode::FAILURE
        }
        Err(e) => {
            eprintln!("healthcheck: {e}");
            ExitCode::FAILURE
        }
    }
}
