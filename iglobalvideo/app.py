"""iGlobalVideo - MVP v0

Tok: pozivni kod -> upload -> izbor jezika -> saglasnost -> sinhronizacija -> download.
Motor za sinhronizaciju je izdvojen u funkcije start_dub / dub_status / fetch_* da bi
kasnije mogao da se zameni sopstvenim pipeline-om bez diranja ostatka aplikacije.
"""

import os
import re
import subprocess
import tempfile
import time
from datetime import datetime, timezone

import requests
import streamlit as st

API = "https://api.elevenlabs.io/v1"
LANGUAGES = {"Spanish": "es", "German": "de", "Portuguese": "pt"}
VIDEO_EXT = {"mp4", "mov", "m4v", "webm"}
AUDIO_EXT = {"mp3", "wav", "m4a"}
POLL_EVERY_SEC = 5
POLL_TIMEOUT_SEC = 20 * 60


# ---------------------------------------------------------------- podesavanja
def cfg(key, default=None):
    """Cita podesavanje iz .streamlit/secrets.toml, pa iz env promenljivih."""
    try:
        if key in st.secrets:
            return st.secrets[key]
    except Exception:
        pass  # nema secrets fajla
    return os.environ.get(key, default)


def as_bool(value):
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


def access_codes():
    raw = cfg("ACCESS_CODES", "")
    if isinstance(raw, str):
        raw = raw.split(",")
    return {str(c).strip().upper() for c in raw if str(c).strip()}


API_KEY = cfg("ELEVENLABS_API_KEY", "")
MOCK_MODE = as_bool(cfg("MOCK_MODE", "false"))
WATERMARK = as_bool(cfg("WATERMARK", "false"))
MAX_VIDEO_MIN = float(cfg("MAX_VIDEO_MINUTES", 3))
MAX_MIN_PER_CODE = float(cfg("MAX_MINUTES_PER_CODE", 10))
FEEDBACK_URL = cfg("FEEDBACK_URL", "")


# ------------------------------------------------------------- pracenje potrosnje
@st.cache_resource
def usage_store():
    """Minuti potroseni po pozivnom kodu. Zivi dok se aplikacija ne restartuje."""
    return {}


def log_event(**fields):
    stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    print("IGV", stamp, " ".join(f"{k}={v}" for k, v in fields.items()), flush=True)


# ------------------------------------------------------------------- medija
def media_duration_sec(path):
    """Trajanje fajla u sekundama (preko ffmpeg-a), ili None ako ne moze da se procita."""
    try:
        import imageio_ffmpeg

        exe = imageio_ffmpeg.get_ffmpeg_exe()
        proc = subprocess.run(
            [exe, "-hide_banner", "-i", path],
            capture_output=True,
            text=True,
            errors="replace",
            timeout=60,
        )
    except Exception:
        return None
    m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", proc.stderr or "")
    if not m:
        return None
    return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))


# ------------------------------------------------------- motor za sinhronizaciju
class DubError(Exception):
    pass


def _headers():
    return {"xi-api-key": API_KEY}


def start_dub(file_name, file_bytes, mime, target_lang, is_video):
    data = {
        "target_lang": target_lang,
        "source_lang": "auto",
        "num_speakers": "0",
        "name": f"igv-{int(time.time())}",
    }
    if is_video and WATERMARK:
        data["watermark"] = "true"
    r = requests.post(
        f"{API}/dubbing",
        headers=_headers(),
        data=data,
        files={"file": (file_name, file_bytes, mime)},
        timeout=600,
    )
    if r.status_code >= 400:
        raise DubError(f"create {r.status_code}: {r.text[:500]}")
    return r.json()["dubbing_id"]


def dub_status(dubbing_id):
    r = requests.get(f"{API}/dubbing/{dubbing_id}", headers=_headers(), timeout=60)
    if r.status_code >= 400:
        raise DubError(f"status {r.status_code}: {r.text[:500]}")
    body = r.json()
    return body.get("status", ""), body.get("error")


def fetch_dubbed_file(dubbing_id, lang):
    r = requests.get(f"{API}/dubbing/{dubbing_id}/audio/{lang}", headers=_headers(), timeout=600)
    if r.status_code >= 400:
        raise DubError(f"download {r.status_code}: {r.text[:500]}")
    return r.content, r.headers.get("content-type", "")


def fetch_srt(dubbing_id, lang):
    """Titl na ciljnom jeziku. Vraca None ako nije dostupan (ne rusi ceo tok)."""
    urls = [
        f"{API}/dubbing/{dubbing_id}/transcripts/{lang}/format/srt",
        f"{API}/dubbing/{dubbing_id}/transcript/{lang}?format_type=srt",
    ]
    for url in urls:
        try:
            r = requests.get(url, headers=_headers(), timeout=60)
        except requests.RequestException:
            continue
        if r.status_code >= 400:
            continue
        if "json" in r.headers.get("content-type", ""):
            try:
                body = r.json()
            except ValueError:
                body = None
            if isinstance(body, str) and body.strip():
                return body
            if isinstance(body, dict):
                for key in ("srt", "content", "transcript"):
                    if isinstance(body.get(key), str) and body[key].strip():
                        return body[key]
            continue
        if r.text.strip():
            return r.text
    return None


def run_dub(file_name, file_bytes, mime, target_lang, is_video, on_progress):
    """Ceo tok sinhronizacije. Vraca (bytes, content_type, srt_ili_None)."""
    if MOCK_MODE:
        for i in range(3):
            on_progress(f"Test mode: step {i + 1} of 3")
            time.sleep(1)
        srt = "1\n00:00:00,000 --> 00:00:03,000\n[test mode - no real dubbing]\n"
        return file_bytes, mime, srt

    on_progress("Uploading your file")
    dubbing_id = start_dub(file_name, file_bytes, mime, target_lang, is_video)
    log_event(event="dub_started", dubbing_id=dubbing_id, lang=target_lang)

    started = time.time()
    while True:
        status, error = dub_status(dubbing_id)
        if status == "dubbed":
            break
        if status == "failed":
            raise DubError(f"failed: {error}")
        elapsed = int(time.time() - started)
        if elapsed > POLL_TIMEOUT_SEC:
            raise DubError(f"timeout after {elapsed}s, dubbing_id={dubbing_id}")
        on_progress(f"Translating and dubbing ({elapsed // 60}:{elapsed % 60:02d} elapsed)")
        time.sleep(POLL_EVERY_SEC)

    on_progress("Preparing your download")
    content, content_type = fetch_dubbed_file(dubbing_id, target_lang)
    srt = fetch_srt(dubbing_id, target_lang)
    return content, content_type, srt


# --------------------------------------------------------------------- UI
st.set_page_config(page_title="iGlobalVideo - Early Access", page_icon="🌍", layout="centered")

st.title("iGlobalVideo")
st.caption("Early access - your video, in another language, in your own voice.")

if MOCK_MODE:
    st.info("Test mode is on: no real dubbing happens and nothing is charged.")

codes = access_codes()
if not codes or (not API_KEY and not MOCK_MODE):
    st.error("The app is not configured yet. Please contact the iGlobalVideo team.")
    log_event(event="config_missing", has_codes=bool(codes), has_key=bool(API_KEY))
    st.stop()

# --- 1. pozivni kod
if not st.session_state.get("code"):
    with st.form("gate"):
        entered = st.text_input("Invite code")
        if st.form_submit_button("Enter"):
            if entered.strip().upper() in codes:
                st.session_state["code"] = entered.strip().upper()
                log_event(event="login", code=st.session_state["code"])
                st.rerun()
            else:
                st.error("That invite code is not valid.")
    st.stop()

code = st.session_state["code"]
used_min = usage_store().get(code, 0.0)
left_min = max(MAX_MIN_PER_CODE - used_min, 0.0)

# --- 2. upload i izbor
st.subheader("1. Upload")
upload = st.file_uploader(
    f"Video or audio, up to {MAX_VIDEO_MIN:g} minutes",
    type=sorted(VIDEO_EXT | AUDIO_EXT),
)

st.subheader("2. Target language")
lang_name = st.selectbox("Dub into", list(LANGUAGES))

st.subheader("3. Voice consent")
consent = st.checkbox(
    "I confirm that I own this content or have permission to use it, and that every "
    "person speaking in it has agreed to have their voice cloned for this dub."
)

st.caption(f"Remaining on this invite code: {left_min:.1f} min")
go = st.button("Dub my video", type="primary", disabled=upload is None)

if go:
    ext = upload.name.rsplit(".", 1)[-1].lower() if "." in upload.name else ""
    is_video = ext in VIDEO_EXT
    file_bytes = upload.getvalue()

    with tempfile.NamedTemporaryFile(suffix=f".{ext}", delete=False) as tmp:
        tmp.write(file_bytes)
        tmp_path = tmp.name
    duration = media_duration_sec(tmp_path)
    try:
        os.unlink(tmp_path)
    except OSError:
        pass

    problem = None
    if not consent:
        problem = "Please confirm the voice consent box first."
    elif duration is None:
        problem = "We could not read this file. Please try an MP4 or MP3."
    elif duration > MAX_VIDEO_MIN * 60:
        problem = (
            f"This file is {duration / 60:.1f} minutes long. "
            f"Early access is limited to {MAX_VIDEO_MIN:g} minutes per file."
        )
    elif duration / 60 > left_min:
        problem = "This invite code has no minutes left. Contact us for more."

    if problem:
        st.warning(problem)
    else:
        target = LANGUAGES[lang_name]
        st.session_state.pop("result", None)
        with st.status("Working on your dub. Keep this tab open.", expanded=True) as box:
            try:
                content, content_type, srt = run_dub(
                    upload.name, file_bytes, upload.type or "", target, is_video, box.write
                )
            except (DubError, requests.RequestException) as exc:
                ref = f"{int(time.time())}"
                log_event(event="dub_error", code=code, ref=ref, detail=repr(exc))
                box.update(label="Something went wrong", state="error")
                st.error(f"We could not finish this dub. Please try again. Reference: {ref}")
            else:
                usage_store()[code] = used_min + duration / 60
                out_is_video = "video" in content_type or (is_video and "audio" not in content_type)
                st.session_state["result"] = {
                    "content": content,
                    "is_video": out_is_video,
                    "srt": srt,
                    "lang": target,
                    "lang_name": lang_name,
                    "stem": upload.name.rsplit(".", 1)[0],
                    "original": file_bytes,
                    "original_is_video": is_video,
                }
                log_event(
                    event="dub_done", code=code, lang=target, minutes=f"{duration / 60:.2f}"
                )
                box.update(label="Done", state="complete", expanded=False)
                st.session_state["refresh"] = True
        if st.session_state.pop("refresh", False):
            st.rerun()  # osvezi prikaz preostalih minuta

# --- 3. rezultat
result = st.session_state.get("result")
if result:
    st.subheader(f"Your {result['lang_name']} dub")
    left, right = st.columns(2)
    with left:
        st.caption("Original")
        (st.video if result["original_is_video"] else st.audio)(result["original"])
    with right:
        st.caption(result["lang_name"])
        (st.video if result["is_video"] else st.audio)(result["content"])

    out_ext = "mp4" if result["is_video"] else "mp3"
    st.download_button(
        f"Download dubbed {'video' if result['is_video'] else 'audio'}",
        data=result["content"],
        file_name=f"{result['stem']}_{result['lang']}.{out_ext}",
        mime="video/mp4" if result["is_video"] else "audio/mpeg",
    )
    if result["srt"]:
        st.download_button(
            "Download subtitles (SRT)",
            data=result["srt"],
            file_name=f"{result['stem']}_{result['lang']}.srt",
            mime="application/x-subrip",
        )
    if FEEDBACK_URL:
        st.link_button("Tell us what you think", FEEDBACK_URL)
