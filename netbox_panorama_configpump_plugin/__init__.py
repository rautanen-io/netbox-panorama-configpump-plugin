"""Top-level package for NetBox Panorama ConfigPump Plugin."""

from __future__ import annotations

from importlib import metadata

__author__ = """Veikko Pankakoski"""
__email__ = "veikko@rautanen.io"
__version__ = metadata.version(__name__)


from netbox.plugins import PluginConfig


class PanoramaConfigPumpConfig(PluginConfig):
    """Plugin configuration for the NetBox Panorama ConfigPump Plugin."""

    name = "netbox_panorama_configpump_plugin"
    verbose_name = "Panorama ConfigPump"
    description = (
        "A NetBox plugin for synchronizing device configs with Palo Alto Panorama, "
        "supporting pull, diff, and push workflows."
    )
    version = __version__
    base_url = "panorama-configpump"
    author = "rautanen.io"
    author_email = "veikko@rautanenyhtiot.fi"
    min_version = "4.7.0"
    max_version = "4.7.99"

    required_settings = []
    default_settings = {
        "default_request_timeout": 60,  # seconds
        "default_filename_prefix": "netbox",
        "ignore_ssl_warnings": False,
        "tokens": {},
        "commit_poll_attempts": 30,
        "commit_poll_interval": 3,  # seconds
        "top_level_menu": False,
        # Device statuses (as stored in main) that may still be pushed from a branch.
        # Only used when netbox-branching is installed.
        "branch_push_allowed_statuses": ["planned", "staged"],
    }

    # pylint: disable=import-outside-toplevel,unused-import
    def ready(self) -> None:
        from . import signals  # noqa: F401

        super().ready()


config = PanoramaConfigPumpConfig  # pylint: disable=invalid-name
