use std::{
    fs::File,
    io::{Read, Seek, SeekFrom},
    path::PathBuf,
    sync::{Arc, Mutex},
    thread,
};
use tiny_http::{Header, Method, Request, Response, Server, StatusCode};
use uuid::Uuid;

type Slot = Arc<Mutex<Option<(String, PathBuf)>>>;
pub struct Media {
    port: u16,
    slot: Slot,
}
impl Media {
    pub fn start() -> Self {
        let server = Arc::new(Server::http("127.0.0.1:0").expect("local media"));
        let port = server.server_addr().to_ip().unwrap().port();
        let slot = Slot::default();
        for _ in 0..4 {
            let server = server.clone();
            let slot = slot.clone();
            thread::spawn(move || {
                for req in server.incoming_requests() {
                    let file = slot
                        .lock()
                        .unwrap()
                        .as_ref()
                        .filter(|(token, _)| token == req.url())
                        .map(|(_, p)| p.clone());
                    if let Some(path) = file {
                        serve(req, path);
                    } else {
                        let _ = req.respond(Response::empty(404));
                    }
                }
            });
        }
        Self { port, slot }
    }
}
#[tauri::command]
pub async fn preview(
    media: tauri::State<'_, Media>,
    id: String,
    export: bool,
    frame: Option<serde_json::Value>,
) -> Result<String, String> {
    let source =
        super::studio(serde_json::json!({"op":"media","id":id,"export":export,"frame":frame}))
            .await?;
    let path = PathBuf::from(
        source
            .as_str()
            .ok_or_else(|| super::message("Clip missing", "Brak klipu"))?,
    );
    let mut slot = media.slot.lock().unwrap();
    if slot.as_ref().is_none_or(|(_, old)| *old != path) {
        *slot = Some((format!("/{}.mp4", Uuid::new_v4()), path))
    }
    Ok(format!(
        "http://127.0.0.1:{}{}",
        media.port,
        slot.as_ref().unwrap().0
    ))
}
fn range(s: &str, len: u64) -> Option<(u64, u64)> {
    let (a, b) = s.strip_prefix("bytes=")?.split_once('-')?;
    let start = if a.is_empty() {
        len.saturating_sub(b.parse().ok()?)
    } else {
        a.parse().ok()?
    };
    let end = if b.is_empty() || a.is_empty() {
        len
    } else {
        len.min(b.parse::<u64>().ok()?.saturating_add(1))
    };
    (start < end).then_some((start, end))
}
fn header(k: &str, v: &str) -> Header {
    Header::from_bytes(k, v).unwrap()
}
fn serve(req: Request, path: PathBuf) {
    if !matches!(req.method(), Method::Get | Method::Head) {
        let _ = req.respond(Response::empty(405));
        return;
    }
    let Ok(mut f) = File::open(path) else {
        let _ = req.respond(Response::empty(404));
        return;
    };
    let len = f.metadata().map_or(0, |m| m.len());
    let mut headers = vec![
        header("Accept-Ranges", "bytes"),
        header("Cache-Control", "no-store"),
        header("Content-Type", "video/mp4"),
    ];
    let (code, start, end) = if let Some(h) = req.headers().iter().find(|h| h.field.equiv("Range"))
    {
        let Some((a, b)) = range(h.value.as_str(), len) else {
            let _ = req.respond(
                Response::empty(416)
                    .with_header(header("Content-Range", &format!("bytes */{len}"))),
            );
            return;
        };
        headers.push(header(
            "Content-Range",
            &format!("bytes {a}-{}/{len}", b - 1),
        ));
        (206, a, b)
    } else {
        (200, 0, len)
    };
    if f.seek(SeekFrom::Start(start)).is_err() {
        let _ = req.respond(Response::empty(500));
        return;
    }
    let size = end - start;
    let _ = req.respond(
        Response::new(
            StatusCode(code),
            headers,
            f.take(size),
            Some(size as usize),
            None,
        )
        .with_chunked_threshold(usize::MAX),
    );
}
#[test]
fn ranges() {
    assert_eq!(range("bytes=0-1", 10), Some((0, 2)));
    assert_eq!(range("bytes=3-", 10), Some((3, 10)));
    assert_eq!(range("bytes=-3", 10), Some((7, 10)));
    assert_eq!(range("bytes=10-", 10), None);
}
