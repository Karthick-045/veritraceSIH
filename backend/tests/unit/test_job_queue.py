import threading
import time

from app.services.job_queue_service import compute_progress_pct, run_concurrent_tasks


def test_compute_progress_pct_with_and_without_analysis():
    assert compute_progress_pct(0, 0, 4, analyzing_done=False, will_run_analysis=True) == 0.0
    assert compute_progress_pct(2, 0, 4, analyzing_done=False, will_run_analysis=True) == 45.0
    assert compute_progress_pct(3, 1, 4, analyzing_done=False, will_run_analysis=True) == 90.0
    assert compute_progress_pct(4, 0, 4, analyzing_done=True, will_run_analysis=True) == 100.0
    assert compute_progress_pct(4, 0, 4, analyzing_done=False, will_run_analysis=False) == 100.0


def test_run_concurrent_tasks_handles_parallel_execution_and_partial_errors():
    active_threads = set()
    seen_callbacks = []

    def worker(item: int):
        active_threads.add(threading.get_ident())
        time.sleep(0.03)
        if item == 2:
            raise ValueError("Simulated corrupt PDF")
        return item * 10

    def on_done(item, res, exc):
        seen_callbacks.append((item, res, str(exc) if exc else None))

    results, errors = run_concurrent_tasks(
        tasks=[1, 2, 3, 4],
        worker_fn=worker,
        max_workers=4,
        on_item_done=on_done,
    )

    assert sorted(results) == [10, 30, 40]
    assert len(errors) == 1
    assert errors[0][0] == 2
    assert len(seen_callbacks) == 4
    # Multiple worker threads used concurrently
    assert len(active_threads) >= 2
