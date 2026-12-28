# hmtree — a family tree you host yourself.
# Copyright (C) 2026 the hmtree contributors
#
# Licensed under the MIT License. See LICENSE.

"""The real client address of a request (A-3): the log's `client.address`, the metrics gate.

A forwarding header is believed only from a trusted peer: anyone can send `X-Forwarded-For`,
and a log or an allow-list that believed it would be written by whoever connected. Kept from the
sign-in code that went with the accounts (hmtree#163); nothing else of it stayed.
"""
import ipaddress
import os

TRUSTED = [p.strip() for p in os.environ.get(
    "HMTREE_TRUSTED_PROXIES", "127.0.0.1/32,::1/128,10.0.0.0/8").split(",") if p.strip()]


def _trusted(peer):
    try:
        ip = ipaddress.ip_address(peer)
    except ValueError:
        return False
    for net in TRUSTED:
        try:
            if ip in ipaddress.ip_network(net, strict=False):
                return True
        except ValueError:
            continue
    return False


def client_ip(request):
    """Real client IP (A-3). Header is believed only from a trusted peer."""
    peer = request.client.host if request.client else "0.0.0.0"
    if not _trusted(peer):
        return peer
    cf = request.headers.get("cf-connecting-ip")
    if cf:
        return cf.strip()
    xff = request.headers.get("x-forwarded-for")
    if xff:
        # leftmost is the original client
        return xff.split(",")[0].strip()
    return peer
