import hashlib
import json
from pathlib import Path

from ..log import logger
from .models import Baseline, MetricIdentity


def _parse_record(key: str, file_path: Path, value: object) -> Baseline | None:
    """Parse one stored record, or report it unreadable and treat it as absent.

    Three places read records out of a baseline file, and each one used to
    decide for itself what a malformed record meant. Two settled on "a record
    we cannot parse is a baseline we do not have"; the third -- the legacy-key
    branch of `load` -- kept raising, so the same damaged bytes made
    `list_baselines` return cleanly and `load` die with a pydantic traceback.
    Deciding it once is what stops a fourth reader from diverging again.

    `save` deliberately does not come through here: it parses a legacy record
    only to decide whether the entry it is superseding is really the same
    metric, and a record it cannot read is simply one it must not delete.
    """
    try:
        return Baseline.model_validate(value)
    except (TypeError, ValueError) as exc:
        logger.error(
            "Baseline record %r in %s is unreadable (%s); treating it as absent.",
            key,
            file_path,
            exc.__class__.__name__,
        )
        return None


class BaselineStore:
    """
    Persists and retrieves Baseline objects.
    Storage structure: {storage_path}/{dataset_name}.json
    """

    def __init__(self, storage_path: str = ".heldtospec/baselines"):
        self.storage_path = Path(storage_path)
        self.storage_path.mkdir(parents=True, exist_ok=True)

    def _get_file_path(self, dataset: str) -> Path:
        """Map a dataset name to a filename, injectively.

        Stripping unsafe characters is not reversible: 'sales.v1' and 'salesv1'
        both collapsed to 'salesv1.json', so two datasets shared one file (and
        an empty or all-punctuation name produced the hidden file '.json').
        A short digest of the original name disambiguates while keeping the
        readable prefix, and still blocks path traversal.
        """
        safe_name = "".join(c for c in dataset if c.isalnum() or c in ("-", "_"))
        digest = hashlib.sha256(dataset.encode("utf-8")).hexdigest()[:8]
        stem = f"{safe_name}-{digest}" if safe_name else digest
        return self.storage_path / f"{stem}.json"

    def save(self, baseline: Baseline) -> None:
        """Save a baseline to disk."""
        dataset = baseline.identity.dataset
        file_path = self._get_file_path(dataset)

        data = {}
        if file_path.exists():
            try:
                with open(file_path) as f:
                    data = json.load(f)
            except json.JSONDecodeError:
                # Never silently discard unreadable data: the previous version
                # started from {} here and then overwrote the file, so a single
                # truncated write destroyed every baseline for the dataset with
                # no warning. Preserve the damaged file for recovery instead.
                backup = file_path.with_suffix(".json.corrupt")
                try:
                    file_path.replace(backup)
                    logger.error(
                        "Baseline file %s was unreadable; preserved as %s. "
                        "Previously stored baselines for this dataset are not "
                        "in the new file.",
                        file_path,
                        backup,
                    )
                except OSError as exc:
                    logger.error(
                        "Baseline file %s is unreadable and could not be backed "
                        "up (%s); refusing to overwrite it.",
                        file_path,
                        exc,
                    )
                    raise

        key = baseline.identity.to_key()
        legacy_key = baseline.identity._legacy_key()
        if legacy_key in data:
            try:
                legacy_baseline = Baseline.model_validate(data[legacy_key])
            except (TypeError, ValueError):
                legacy_baseline = None
            if (
                legacy_baseline is not None
                and legacy_baseline.identity == baseline.identity
            ):
                del data[legacy_key]
        data[key] = baseline.model_dump(mode="json")

        # Write via a temp file and atomic replace so an interrupted write can
        # never leave a half-written (and therefore unreadable) baseline file.
        tmp_path = file_path.with_suffix(".json.tmp")
        with open(tmp_path, "w") as f:
            json.dump(data, f, indent=2)
        tmp_path.replace(file_path)

    def load(self, identity: MetricIdentity) -> Baseline | None:
        """Load a baseline for a specific metric."""
        file_path = self._get_file_path(identity.dataset)
        if not file_path.exists():
            return None

        try:
            with open(file_path) as f:
                data = json.load(f)
        except json.JSONDecodeError:
            return None

        # Consistent with the unreadable-file path above, which returns None:
        # a record we cannot parse is a baseline we do not have. Logged rather
        # than swallowed, so it is not indistinguishable from never having been
        # written.
        key = identity.to_key()
        if key in data:
            return _parse_record(key, file_path, data[key])

        # Baselines written before canonical identity keys used a delimiter
        # join. Read those files during migration, but verify the embedded
        # identity because the legacy representation was not injective.
        legacy_key = identity._legacy_key()
        legacy_value = data.get(legacy_key)
        if legacy_value is not None:
            baseline = _parse_record(legacy_key, file_path, legacy_value)
            if baseline is not None and baseline.identity == identity:
                return baseline
        return None

    def list_baselines(self, dataset: str | None = None) -> list[Baseline]:
        """List all stored baselines, optionally filtered by dataset."""
        baselines = []
        if dataset:
            files = [self._get_file_path(dataset)]
        else:
            files = list(self.storage_path.glob("*.json"))

        for file_path in files:
            if file_path.exists():
                try:
                    with open(file_path) as f:
                        data = json.load(f)
                except json.JSONDecodeError:
                    # Say so rather than returning a silently short list.
                    logger.error(
                        "Skipping unreadable baseline file %s (invalid JSON).",
                        file_path,
                    )
                    continue
                for key, value in data.items():
                    # One damaged record must not take the rest with it. The
                    # unreadable-*file* path above logs and continues for
                    # exactly this reason - "say so rather than returning a
                    # silently short list" - but a malformed record inside a
                    # readable file raised straight out of `list_baselines`,
                    # which is worse than a short list: it is no list at all,
                    # for every dataset in the store.
                    baseline = _parse_record(key, file_path, value)
                    if baseline is None:
                        continue
                    # Filter on identity, not just on which file it came from:
                    # relying on the filename alone leaked other datasets'
                    # baselines whenever two names shared a file.
                    if dataset is not None and baseline.identity.dataset != dataset:
                        continue
                    baselines.append(baseline)
        return baselines
