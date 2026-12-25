"""Writes the setup for WhatsApp, Messenger and the other chat services. `./quick-reply chats` runs it, for the ones named.

They come through mautrix's bridges (https://docs.mau.fi), unmodified: each signs in as one more of your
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
    # Telegram wants an ID and hash of your own, which the page asks for. The bridge waits for them: see finish().
    "telegram": {"title": "Telegram", "port": 29317, "waits": True, "network": {
        "device_info": {"device_model": "Quick Reply"},  # What Telegram lists it as, under Devices.
        "animated_sticker": {"target": "disable"}}, "bridge": {"view_limited_media": True}},
    "signal": {"title": "Signal", "port": 29328, "network": {
        "device_name": "Quick Reply",  # What Signal lists it as, under Linked devices.
        "displayname_template": '{{or .ContactName .ProfileName .PhoneNumber "Unknown"}}',
        "number_in_topic": False}, "bridge": {"view_limited_media": True}},  # Marks what may be seen once, so it isn't shown.
    "instagram": {"title": "Instagram", "port": 29330, "network": {
        "displayname_template": '{{or .DisplayName .Username "Unknown"}}',
        "disable_view_once": True, "thread_backfill": {"batch_count": 0}}},
    # An older kind of bridge, whose settings go elsewhere: see older().
    "discord": {"title": "Discord", "port": 29334, "older": True, "network": {
        "channel_name_template": "{{if or (eq .Type 3) (eq .Type 4)}}{{.Name}}{{else}}#{{.Name}}{{end}}",
        "startup_private_channel_create_limit": 10, "animated_sticker": {"target": "disable"},
        "autojoin_thread_on_open": False, "forbid_dming_strangers": True,  # What people do by hand, and programs get noticed for.
        "backfill": {"forward_limits": {"initial": {"dm": 10, "channel": 0, "thread": 0}, "missed": {"dm": 20, "channel": 20, "thread": 20}}}}},
}
# A deleted or disappearing message goes from the disk too, within minutes, and isn't copied to an index for searching.
FORGETTING = {"redaction_retention_period": "1m", "enable_search": False}
FIRST = ("whatsapp", "messenger")  # What there was before any could be chosen, and what you get without choosing.


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with os.fdopen(os.open(path + ".new", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(path + ".new", path)  # Whole or not at all, as a bridge may be waiting for it.


def config(path, content):
    """JSON is YAML too."""
    write(path, json.dumps(content, indent=2) + "\n")


def registration(name, token, hs_token, url, sender, mine, exclusive):
    return {"id": name, "url": url, "as_token": token, "hs_token": hs_token, "sender_localpart": sender,
            "rate_limited": False, "namespaces": {"users": [{"regex": r, "exclusive": exclusive} for r in mine]}}


def added(env):
    """The services that have been set up."""
    if not env.get("QR_MATRIX_TOKEN"):
        return []
    return [n for n in env.get("QR_CHATS", ",".join(FIRST)).split(",") if n in BRIDGES]


def finish(folder, name, network):
    """Lets a bridge start that was waiting for something only its owner has. That stays in its own folder."""
    with open(os.path.join(folder, name, "waiting.json"), encoding="utf-8") as f:
        content = json.load(f)
    content["network"].update(network)
    config(os.path.join(folder, name, "config.yaml"), content)


def waiting(folder, name):
    return bool(BRIDGES[name].get("waits")) and not os.path.exists(os.path.join(folder, name, "config.yaml"))


def set_up(folder, settings, names=FIRST):
    """Adds those that aren't there yet, and says which. What's already there keeps its tokens, sign-ins and messages,
    as the bridges keep their own state beside these files."""
    env = settings.all()
    before = added(env)
    names = [n for n in BRIDGES if n in names and n not in before]
    if not names:
        return []
    new = lambda: secrets.token_urlsafe(48)
    me_token, manage = env.get("QR_MATRIX_TOKEN") or new(), env.get("QR_BRIDGE_SECRET") or new()
    server = r":" + DOMAIN.replace(".", r"\.")
    regs = os.path.join(folder, "matrix")
    home = os.path.join(regs, "homeserver.yaml")
    if before:  # Read first, so that nothing has changed if this can't be done.
        with open(home, encoding="utf-8") as f:
            matrix = json.load(f)
    else:
        matrix = first(regs, me_token, server)
    for name in names:
        b, token, hs_token = BRIDGES[name], new(), new()
        config(os.path.join(regs, name + ".yaml"), registration(
            name, token, hs_token, "http://%s:%d" % (name, b["port"]), new()[:20],
            ["^@%sbot%s$" % (name, server), "^@%s_.*%s$" % (name, server)], True))
        made = {
            "network": b["network"],
            "bridge": dict({"personal_filtering_spaces": False, "private_chat_portal_meta": True, "bridge_matrix_leave": False,
                            "permissions": {ME: "admin"}}, **b.get("bridge", {})),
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
        }
        config(os.path.join(folder, name, "waiting.json" if b.get("waits") else "config.yaml"), older(made) if b.get("older") else made)
    known = matrix["app_service_config_files"]
    known += [f for f in ("/data/%s.yaml" % name for name in names) if f not in known]
    matrix.update(FORGETTING)
    config(home, matrix)
    settings.save({"QR_MATRIX_URL": env.get("QR_MATRIX_URL") or MATRIX, "QR_MATRIX_TOKEN": me_token, "QR_BRIDGE_SECRET": manage,
                   "QR_CHATS": ",".join(before + names)})
    return names


def older(made):
    """The same settings, laid out for a bridge from before they were put in order."""
    return {
        "homeserver": made["homeserver"], "logging": made["logging"],
        "appservice": dict({k: v for k, v in made["appservice"].items() if k != "username_template"}, database=made["database"]),
        "bridge": dict(made["network"], username_template=made["appservice"]["username_template"], private_chat_portal_meta="always",
                       permissions=made["bridge"]["permissions"], login_shared_secret_map=made["double_puppet"]["secrets"],
                       provisioning=dict(made["provisioning"], prefix="/_matrix/provision"), **made["matrix"]),
    }


def first(regs, me_token, server):
    """The Matrix server's own files, apart from its settings, which this returns."""
    config(os.path.join(regs, "me.yaml"), registration("me", me_token, secrets.token_urlsafe(48), None, secrets.token_urlsafe(15), ["@.*" + server], False))
    key = SigningKey.generate()
    write(os.path.join(regs, "signing.key"), "ed25519 a_%s %s\n" % (
        secrets.token_hex(2), base64.b64encode(bytes(key)).decode().rstrip("=")))
    config(os.path.join(regs, "log.yaml"), {
        "version": 1, "formatters": {"plain": {"format": "%(levelname)s %(name)s: %(message)s"}},
        "handlers": {"out": {"class": "logging.StreamHandler", "formatter": "plain"}},
        "root": {"level": "WARNING", "handlers": ["out"]}, "disable_existing_loggers": False})
    return {
        "server_name": DOMAIN, "report_stats": False, "pid_file": "/tmp/matrix.pid",
        "listeners": [{"port": 8008, "type": "http", "tls": False, "bind_addresses": ["0.0.0.0"], "resources": [{"names": ["client"]}]}],
        "database": {"name": "sqlite3", "args": {"database": "/data/matrix.db"}},
        "media_store_path": "/data/media", "log_config": "/data/log.yaml", "signing_key_path": "/data/signing.key",
        "registration_shared_secret": secrets.token_urlsafe(48), "macaroon_secret_key": secrets.token_urlsafe(48), "form_secret": secrets.token_urlsafe(48),
        "enable_registration": False, "trusted_key_servers": [], "suppress_key_server_warning": True,
        "federation_domain_whitelist": [], "url_preview_enabled": False, "presence": {"enabled": False},
        "app_service_config_files": ["/data/me.yaml"],
        "retention": {"enabled": True, "default_policy": {"min_lifetime": "1d", "max_lifetime": KEEP},
                      "allowed_lifetime_min": "1d", "allowed_lifetime_max": KEEP,
                      "purge_jobs": [{"longest_max_lifetime": KEEP, "interval": "12h"}]},
        "media_retention": {"local_media_lifetime": KEEP, "remote_media_lifetime": KEEP},
    }


def listed(names):
    titles = [BRIDGES[n]["title"] for n in names]
    return " and ".join(filter(None, (", ".join(titles[:-1]), titles[-1])))


def main(folder, names):
    unknown = [n for n in names if n not in BRIDGES]
    if unknown:
        return "There's no %s. Choose from: %s" % (unknown[0], " ".join(BRIDGES))
    names = names or FIRST
    try:
        done = set_up(folder, Settings(os.environ["QR_SETTINGS"]), names)
    except ValueError:
        return "Nothing was changed: %s/matrix/homeserver.yaml isn't as Quick Reply wrote it." % folder
    if done:
        print("Set up %s." % listed(done))
    if len(done) < len(names):
        old = [n for n in names if n not in done]
        print("%s %s already set up." % (listed(old), "was" if len(old) == 1 else "were"))


if __name__ == "__main__":
    os.umask(0o077)
    sys.exit(main(sys.argv[1], sys.argv[2:]))
