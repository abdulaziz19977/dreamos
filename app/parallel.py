"""Parallel subagents — run several INDEPENDENT read-only jobs at once (a thread pool) so big fan-out work (audit many projects,
check many sites) finishes fast instead of one at a time. Only for work that doesn't change anything and doesn't need approval, so
there are no permission races; anything side-effectful stays sequential through the normal gate."""
from concurrent.futures import ThreadPoolExecutor, as_completed


def pmap(fn, items, workers=4, timeout=180):
    """Run fn(item) over items in parallel. -> list of (item, result_or_exception) in input order. Exceptions are captured, not raised."""
    items = list(items)
    if not items:
        return []
    workers = max(1, min(workers, len(items), 8))
    out = [None] * len(items)
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = {ex.submit(fn, it): i for i, it in enumerate(items)}
        for f in as_completed(futs, timeout=timeout * len(items)):
            i = futs[f]
            try:
                out[i] = (items[i], f.result())
            except Exception as e:
                out[i] = (items[i], e)
    return out
