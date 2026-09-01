import concurrent.futures
from typing import Callable, Iterable, Iterator, TypeVar

from .config.models import DegradationPolicy
from .log import logger

T = TypeVar("T")
R = TypeVar("R")


class ResilientExecutor:
    """
    Executes tasks while enforcing a DegradationPolicy.
    Can run tasks sequentially or in parallel if an underlying executor is provided.
    """

    def __init__(self, policy: DegradationPolicy):
        self.policy = policy
        self.failure_count = 0
        self.success_count = 0
        self.total_count = 0

    def map(
        self,
        func: Callable[[T], R],
        items: Iterable[T],
        executor: concurrent.futures.Executor | None = None,
        task_name_fn: Callable[[T], str] | None = None,
    ) -> Iterator[R]:
        """
        Applies func to items, yielding results.
        Handles failures according to policy.

        Args:
            func: The function to apply to each item.
            items: The items to process.
            executor: Optional concurrent.futures.Executor for parallel execution.
            task_name_fn: Optional function to generate a task name for logging from an item.

        Yields:
            The results of successfully executed tasks.

        Raises:
            Exception: If continue_on_error is False (on first error) or if abort thresholds are reached.
        """
        # Materialize list to support percentage calculations (requires total count)
        # This breaks streaming for infinite iterators, but is required for percentage policy.
        # If we want to support streaming, we'd need to assume total is unknown or passed explicitly.
        # For now, we assume finite lists.
        item_list = list(items)
        # Reset the whole counter set, not just total_count. Resetting the
        # denominator while carrying the numerator over from a previous batch
        # made the failure ratio meaningless: 5 failures recorded against a
        # later 2-item batch evaluated as 250% and aborted a batch in which
        # nothing had failed.
        #
        # Callers that accumulate deliberately across many items use
        # record_result() and never call map(), so they are unaffected.
        self.total_count = len(item_list)
        self.success_count = 0
        self.failure_count = 0

        if executor:
            return self._execute_parallel(func, item_list, executor, task_name_fn)
        else:
            return self._execute_sequential(func, item_list, task_name_fn)

    def record_result(
        self,
        is_success: bool,
        error: Exception | str | None = None,
        task_name: str = "Task",
    ) -> None:
        """
        Manually record a result result to track against the policy.
        Useful when not using map() or when logic dictates success/failure.
        """
        if is_success:
            self.success_count += 1
        else:
            err_obj = (
                Exception(error)
                if isinstance(error, str)
                else (error or Exception("Unknown failure"))
            )
            self._handle_failure(task_name, err_obj)

    def _execute_sequential(
        self,
        func: Callable[[T], R],
        items: list[T],
        task_name_fn: Callable[[T], str] | None,
    ) -> Iterator[R]:
        for i, item in enumerate(items):
            self._check_abort()
            name = task_name_fn(item) if task_name_fn else f"Item {i}"
            try:
                result = func(item)
                self.success_count += 1
                yield result
            except Exception as e:
                self._handle_failure(name, e)

    def _execute_parallel(
        self,
        func: Callable[[T], R],
        items: list[T],
        executor: concurrent.futures.Executor,
        task_name_fn: Callable[[T], str] | None,
    ) -> Iterator[R]:
        futures = []
        for i, item in enumerate(items):
            name = task_name_fn(item) if task_name_fn else f"Item {i}"
            fut = executor.submit(func, item)
            futures.append((fut, name))

        # Submission order is the public order. The futures run concurrently,
        # but completion timing must not reorder otherwise identical results.
        for future, name in futures:
            try:
                result = future.result()
                self.success_count += 1
                yield result
            except Exception as e:
                self._handle_failure(name, e)

    def _handle_failure(self, task_name: str, error: Exception) -> None:
        self.failure_count += 1

        if not self.policy.continue_on_error:
            # Re-raised, so the caller reports it. Naming the task is what this
            # layer adds; restating the error would make it appear twice.
            logger.error("Task '%s' failed; aborting.", task_name)
            raise error

        # Swallowed under degradation, so this line is the only record of it
        # and must carry the error in full.
        logger.error("Task '%s' failed: %s", task_name, error)
        self._check_abort()

    def _check_abort(self) -> None:
        if (
            self.policy.max_failures is not None
            and self.failure_count > self.policy.max_failures
        ):
            msg = f"Aborting: Max failures ({self.policy.max_failures}) reached."
            logger.error(msg)
            raise RuntimeError(msg)

        if self.policy.max_failure_percentage is not None and self.total_count > 0:
            current_pct = self.failure_count / self.total_count
            if current_pct > self.policy.max_failure_percentage:
                msg = f"Aborting: Max failure percentage ({self.policy.max_failure_percentage:.1%}) reached."
                logger.error(msg)
                raise RuntimeError(msg)
