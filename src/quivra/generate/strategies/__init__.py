def warn_unsupported(spec, supported: set, generator: str) -> None:
    """Say so when a declared option is not implemented here.

    Silently substituting uniform for a requested distribution is the shape
    that made `EXPONENTIAL` byte-identical to `UNIFORM` - no test could tell
    the two apart, and a config asking for skew got a flat distribution with
    nothing said.
    """
    from quivra.generate.models import DistributionType
    from quivra.log import logger

    if (
        spec.distribution not in supported
        and spec.distribution != DistributionType.UNIFORM
    ):
        logger.warning(
            "Column '%s' requests distribution '%s', which the %s generator "
            "does not implement - generating uniform values instead.",
            spec.name,
            spec.distribution.value,
            generator,
        )
    if spec.allowed_values:
        logger.warning(
            "Column '%s' declares allowed_values, which the %s generator does "
            "not implement - the generated values will not come from that set.",
            spec.name,
            generator,
        )
