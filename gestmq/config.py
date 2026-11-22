"""Runtime settings from environment variables.

On the Raspberry Pi the systemd units read them from /etc/gestmq/gestmq.env.
"""

from __future__ import annotations

import os
from dataclasses import dataclass


def env(name: str, default: str) -> str:
    """Value of GESTMQ_<name>, or the default."""
    return os.environ.get(f"GESTMQ_{name}", default)


@dataclass(frozen=True)
class BrokerSettings:
    host: str
    port: int
    keepalive: int

    @classmethod
    def from_env(cls, default_host: str = "localhost") -> BrokerSettings:
        return cls(
            host=env("BROKER_HOST", default_host),
            port=int(env("BROKER_PORT", "1883")),
            keepalive=int(env("KEEPALIVE", "10")),
        )
