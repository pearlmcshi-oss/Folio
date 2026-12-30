"""Optional hosted telemetry. Only report explicit operations and code locations."""
from contextlib import contextmanager, suppress
from pathlib import Path
import hashlib
import os
import threading
import traceback
import warnings

_root = Path(__file__).resolve().parent
_lock = threading.Lock()
_sdk = None


def setup(st=None):
    global _sdk
    with _lock:
        if _sdk is not None:
            return
        if st is not None:
            with suppress(FileNotFoundError):
                st.secrets.get("SENTRY_DSN")  # Load top-level keys into the environment.
        if not os.getenv("SENTRY_DSN"):
            return
        try:
            import sentry_sdk
            import sentry_sdk.logger
            env = os.getenv("SENTRY_ENVIRONMENT", "production")
            digest = hashlib.sha256()
            for path in sorted(_root.glob("*.py")):
                digest.update(path.read_bytes())
            sentry_sdk.init(
                dsn=os.environ["SENTRY_DSN"], environment=env,
                release=os.getenv("SENTRY_RELEASE") or "folio-web@" + digest.hexdigest()[:16],
                server_name="folio", default_integrations=False, auto_enabling_integrations=False,
                auto_session_tracking=False, max_breadcrumbs=0, trace_propagation_targets=[],
                traces_sample_rate=1.0 if env == "development" else 0.1,
                data_collection={"user_info": False, "stack_frame_variables": False,
                                 "gen_ai": {"inputs": False, "outputs": False},
                                 "http_bodies": [], "frame_context_lines": 0},
            )
            _sdk = sentry_sdk
        except Exception:
            warnings.warn("Folio monitoring unavailable. Check SDK installation and Sentry settings.")


def report(exc):
    if _sdk is None:
        return
    with suppress(Exception):
        frames = [
            dict(filename=Path(f.filename).name, function=f.name, lineno=f.lineno,
                 context_line=f.line, in_app=True)
            for f in traceback.extract_tb(exc.__traceback__)
            if Path(f.filename).resolve().parent == _root
        ]
        # Provider exceptions can contain API keys and entire user prompts.
        error = {"type": type(exc).__name__, "value": "Folio operation failed"}
        if frames:
            error["stacktrace"] = {"frames": frames}
        _sdk.capture_event({"level": "error", "exception": {"values": [error]}})
        _sdk.logger.error("Folio operation failed")


@contextmanager
def observe(name, expected):
    span = None
    if _sdk:
        with suppress(Exception):
            span = _sdk.start_span(name=name)
    try:
        yield
    except expected:
        raise
    except Exception as exc:
        report(exc)
        if span:
            with suppress(Exception):
                span.set_status("internal_error")
        raise
    else:
        if _sdk and name == "Folio research":
            with suppress(Exception):
                _sdk.logger.info("Folio research completed")
    finally:
        if span:
            with suppress(Exception):
                span.end()


def flush():
    if _sdk:
        with suppress(Exception):
            _sdk.flush(timeout=3)
