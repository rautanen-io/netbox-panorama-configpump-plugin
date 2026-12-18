"""
Optional netbox-branching support.

Records the active branch when a job is queued and activates it when the job runs,
decides which devices may be pushed from a branch, and adds the branch name to
Panorama commit comments. Does nothing when netbox-branching is not installed or no
branch is active.
"""

from __future__ import annotations

from collections.abc import Iterable
from contextlib import AbstractContextManager, nullcontext
from typing import Any
from xml.sax.saxutils import escape as xml_escape

from dcim.models import Device
from django.db import DEFAULT_DB_ALIAS
from netbox.plugins import get_plugin_config

PLUGIN_NAME = "netbox_panorama_configpump_plugin"

# Device names listed in a refusal message before the rest are summarised as a count.
_MAX_NAMES_IN_MESSAGE = 5


class BranchUnavailableError(Exception):
    """The branch a job was queued from no longer exists or cannot be used."""


def get_active_branch() -> Any | None:
    """Return the active Branch, or None if no branch is active or netbox-branching is
    not installed."""

    try:
        # pylint: disable=import-outside-toplevel
        from netbox_branching.contextvars import active_branch
    except ImportError:
        return None
    return active_branch.get()


def branching_installed() -> bool:
    """Return True if netbox-branching is installed."""

    try:
        # pylint: disable=import-outside-toplevel,unused-import
        import netbox_branching  # noqa: F401
    except ImportError:
        return False
    return True


def get_active_branch_id() -> int | None:
    """Return the primary key of the active Branch, or None."""

    branch = get_active_branch()
    return branch.pk if branch else None


def branch_context(branch_id: int | None) -> AbstractContextManager:
    """
    Return a context manager that activates the branch with the given ID, or one that
    does nothing when branch_id is None.

    Raises BranchUnavailableError if the branch has been deleted, or is in a state in
    which its data cannot be used (e.g. merged, archived or mid-migration). A syncing
    branch is accepted: jobs queued by signals during a sync are released when the
    sync commits, a moment before the branch is marked ready again.
    """

    if branch_id is None:
        return nullcontext()

    # pylint: disable=import-outside-toplevel
    from netbox_branching.choices import BranchStatusChoices
    from netbox_branching.models import Branch
    from netbox_branching.utilities import activate_branch

    branch = Branch.objects.filter(pk=branch_id).first()
    if branch is None:
        raise BranchUnavailableError(
            f"The branch this job was started from (ID {branch_id}) no longer exists."
        )

    if branch.status not in (BranchStatusChoices.READY, BranchStatusChoices.SYNCING):
        raise BranchUnavailableError(
            f"Branch '{branch}' cannot be used (status: {branch.status})."
        )

    return activate_branch(branch)


def get_panorama_comment(change_id: str) -> str:
    """
    Return the text used for Panorama's config lock, commit lock and commit
    description. When pushing from a branch, the branch name is included so Panorama's
    commit history shows which branch a change came from.

    The text goes into XML API commands, so it is XML-escaped; branch names are free
    text.
    """

    comment = f"NetBox change ID: {change_id}"
    branch = get_active_branch()
    if branch is not None:
        comment += f", branch: {branch}"
    return xml_escape(comment)


def get_push_block_reason(devices: Iterable[Device]) -> str | None:
    """
    Return why the given devices may not be pushed from the active branch, or None if
    they may.

    A device in production has its Panorama configuration pushed from main. Pushing it
    from a branch would overwrite its Panorama templates and device groups with the
    branch's version, and the next push from main would overwrite them back. So within
    a branch, a device may be pushed only if it was created in that branch, or if its
    status in main is one of the branch_push_allowed_statuses setting (by default
    planned or staged). Outside a branch nothing is blocked.

    The status is read from main, not the branch, so setting the device to active in
    the branch ahead of cutover does not lock it out.
    """

    branch = get_active_branch()
    if branch is None:
        return None

    allowed_statuses = set(
        get_plugin_config(PLUGIN_NAME, "branch_push_allowed_statuses")
    )

    devices = list(devices)
    # Queries main explicitly; the router would otherwise send this to the branch.
    main_statuses = dict(
        Device.objects.using(DEFAULT_DB_ALIAS)
        .filter(pk__in=[device.pk for device in devices])
        .values_list("pk", "status")
    )
    blocked = [
        (device, main_statuses[device.pk])
        for device in devices
        if device.pk in main_statuses
        and main_statuses[device.pk] not in allowed_statuses
    ]
    if not blocked:
        return None

    names = ", ".join(
        f"'{device}' ({status})" for device, status in blocked[:_MAX_NAMES_IN_MESSAGE]
    )
    if len(blocked) > _MAX_NAMES_IN_MESSAGE:
        names += f" and {len(blocked) - _MAX_NAMES_IN_MESSAGE} more"

    allowed = ", ".join(sorted(allowed_statuses)) or "none"
    return (
        f"Cannot push from branch '{branch}': {names} in main. From a branch, only "
        "devices created in the branch, or with one of these statuses in main, can be "
        f"pushed: {allowed}."
    )


def get_branch_change_reason(page_branch_id: str | None) -> str | None:
    """
    Return why a push confirmed on a page opened in a different branch must be
    refused, or None if the active branch has not changed since the page was opened.

    page_branch_id is the branch ID the confirmation page was rendered with ("" for
    main). The active branch is stored in a cookie shared by all browser tabs, so it
    can change between opening the page and submitting it.
    """

    branch = get_active_branch()
    current_id = str(branch.pk) if branch else ""
    if (page_branch_id or "") == current_id:
        return None

    now = f"branch '{branch}'" if branch else "main"
    return (
        "The active branch changed after this page was opened. You are now working "
        f"in {now}. Review the page again before pushing."
    )
