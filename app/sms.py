"""Sending text messages (SMS).

For now there is only a test mode: the message is printed in the server log.
To use a real SMS provider (e.g. MSG91, Twilio or Fast2SMS), add it here as
another SMS_PROVIDER value; nothing else in the app needs to change.
"""

import logging

from app.config import Settings

log = logging.getLogger("stray_rescue.sms")


def send_sms(phone: str, message: str, settings: Settings) -> None:
    if settings.sms_provider == "log":
        log.warning("SMS (test mode, not really sent)\nTo: %s\n%s", phone, message)
        return
    raise RuntimeError(f"Unknown SMS_PROVIDER {settings.sms_provider!r}")
