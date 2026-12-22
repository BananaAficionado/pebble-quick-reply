"""Writes the setup for WhatsApp and Messenger. `./quick-reply chats` runs it once.

Both come through mautrix's bridges (https://docs.mau.fi), unmodified: each signs in as one more of your
linked devices, and passes messages to a Matrix server that only Quick Reply can reach. Their settings
here are the projects' own, apart from what keeps traffic low and logs free of messages.
"""

import base64
import json
import os
import secrets
import sys

from nacl.signing import SigningKey

from .settings import Settings

DOMAIN = "quickreply.local"
ME = "@me:" + DOMAIN
MATRIX = "http://matrix:8008"
KEEP = "7d"  # How long messages stay on this computer.
BRIDGES = {
    "whatsapp": {"title": "WhatsApp", "port": 29318, "network": {
        "os_name": "Quick Reply",  # What WhatsApp lists it as, under Linked devices.
        "displayname_template": '{{or .FullName .BusinessName .PushName .Phone .RedactedPhone "Unknown"}}',
        "enable_status_broadcast": False,
        "history_sync": {"max_initial_conversations": 15, "request_full_sync": False,
                         "media_requests": {"auto_request_media": False}}}},
    "messenger": {"title": "Messenger", "port": 29319, "network": {
        "displayname_template": '{{or .DisplayName .Username "Unknown"}}',
        "thread_backfill": {"batch_count": 0}}},
}


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
        f.write(text)


def config(path, content):
    """JSON is YAML too."""
    write(path, json.dumps(content, indent=2) + "\n")


def registration(name, token, hs_token, url, sender, mine, exclusive):
    return {"id": name, "url": url, "as_token": token, "hs_token": hs_token, "sender_localpart": sender,
            "rate_limited": False, "namespaces": {"users": [{"regex": r, "exclusive": exclusive} for r in mine]}}


def set_up(folder, settings):
    """Does nothing the second time, as the bridges keep their own state beside these files."""
    if settings.all().get("QR_MATRIX_TOKEN"):
        return False
    new = lambda: secrets.token_urlsafe(48)
    me_token, manage = new(), new()
    server = r":" + DOMAIN.replace(".", r"\.")
    regs = os.path.join(folder, "matrix")
    config(os.path.join(regs, "me.yaml"), registration("me", me_token, new(), None, new()[:20], ["@.*" + server], False))
    for name, b in BRIDGES.items():
        token, hs_token = new(), new()
        config(os.path.join(regs, name + ".yaml"), registration(
            name, token, hs_token, "http://%s:%d" % (name, b["port"]), new()[:20],
            ["^@%sbot%s$" % (name, server), "^@%s_.*%s$" % (name, server)], True))
        config(os.path.join(folder, name, "config.yaml"), {
            "network": b["network"],
            "bridge": {"personal_filtering_spaces": False, "private_chat_portal_meta": True, "bridge_matrix_leave": False,
                       "permissions": {ME: "admin"}},
            "database": {"type": "sqlite3-fk-wal", "uri": "file:/data/%s.db?_txlock=immediate" % name},
            "homeserver": {"address": MATRIX, "domain": DOMAIN},
            "appservice": {"address": "http://%s:%d" % (name, b["port"]), "hostname": "0.0.0.0", "port": b["port"], "id": name,
                           "bot": {"username": name + "bot", "displayname": b["title"] + " bridge"},
                           "as_token": token, "hs_token": hs_token, "username_template": name + "_{{.}}"},
            # Tells us whether each reply really reached the other service.
            "matrix": {"message_status_events": True, "message_error_notices": False, "federate_rooms": False},
            "provisioning": {"shared_secret": manage},
            "backfill": {"enabled": True, "max_initial_messages": 10, "max_catchup_messages": 20},
            "double_puppet": {"secrets": {DOMAIN: "as_token:" + me_token}},
            "logging": {"min_level": "warn", "writers": [{"type": "stdout", "format": "pretty"}]},
        })
    key = SigningKey.generate()
    write(os.path.join(regs, "signing.key"), "ed25519 a_%s %s\n" % (
        secrets.token_hex(2), base64.b64encode(bytes(key)).decode().rstrip("=")))
    config(os.path.join(regs, "log.yaml"), {
        "version": 1, "formatters": {"plain": {"format": "%(levelname)s %(name)s: %(message)s"}},
        "handlers": {"out": {"class": "logging.StreamHandler", "formatter": "plain"}},
        "root": {"level": "WARNING", "handlers": ["out"]}, "disable_existing_loggers": False})
    config(os.path.join(regs, "homeserver.yaml"), {
        "server_name": DOMAIN, "report_stats": False, "pid_file": "/tmp/matrix.pid",
        "listeners": [{"port": 8008, "type": "http", "tls": False, "bind_addresses": ["0.0.0.0"], "resources": [{"names": ["client"]}]}],
        "database": {"name": "sqlite3", "args": {"database": "/data/matrix.db"}},
        "media_store_path": "/data/media", "log_config": "/data/log.yaml", "signing_key_path": "/data/signing.key",
        "registration_shared_secret": new(), "macaroon_secret_key": new(), "form_secret": new(),
        "enable_registration": False, "trusted_key_servers": [], "suppress_key_server_warning": True,
        "federation_domain_whitelist": [], "url_preview_enabled": False, "presence": {"enabled": False},
        "app_service_config_files": ["/data/me.yaml"] + ["/data/%s.yaml" % name for name in BRIDGES],
        "retention": {"enabled": True, "default_policy": {"min_lifetime": "1d", "max_lifetime": KEEP},
                      "allowed_lifetime_min": "1d", "allowed_lifetime_max": KEEP,
                      "purge_jobs": [{"longest_max_lifetime": KEEP, "interval": "12h"}]},
        "media_retention": {"local_media_lifetime": KEEP, "remote_media_lifetime": KEEP},
    })
    settings.save({"QR_MATRIX_URL": MATRIX, "QR_MATRIX_TOKEN": me_token, "QR_BRIDGE_SECRET": manage})
    return True


if __name__ == "__main__":
    os.umask(0o077)
    done = set_up(sys.argv[1], Settings(os.environ["QR_SETTINGS"]))
    print("Set up WhatsApp and Messenger." if done else "WhatsApp and Messenger were already set up.")
