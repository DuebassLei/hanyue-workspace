"""Common queue boundary for image-generation jobs.

Callers retain responsibility for validation, permissions and domain state.
Transactional submission only creates the job; its caller commits and dispatches it.
"""

from copy import deepcopy

from ..core import queue


def submit(
    db,
    *,
    owner_user_id: str,
    payload: dict,
    transactional: bool = False,
    kind: str = "image-generation",
):
    create = queue.create_job if transactional else queue.enqueue
    return create(
        db,
        owner_user_id=owner_user_id,
        queue="ai-image",
        kind=kind,
        payload=deepcopy(payload),
    )


def submit_chain(
    db,
    *,
    owner_user_id: str,
    payloads: list[dict],
    kind: str = "image-generation",
):
    """Create an ordered image chain; only the first member is dispatched."""
    return queue.enqueue_chain(
        db,
        owner_user_id=owner_user_id,
        queue="ai-image",
        kind=kind,
        payloads=[deepcopy(payload) for payload in payloads],
    )
