from quivra.capabilities import ScopeCapability


def test_scope_capability_enum_members():
    # Verify key members exist
    assert ScopeCapability.ITERATES_OVER_COLUMNS in ScopeCapability
    assert ScopeCapability.PROVIDES_FULL_DATASOURCE in ScopeCapability
    assert ScopeCapability.ACCEPTS_DATASOURCE_GROUPING in ScopeCapability


def test_scope_capability_str():
    # Verify string representation
    cap = ScopeCapability.ITERATES_OVER_COLUMNS
    assert str(cap) == "ITERATES_OVER_COLUMNS"
    assert cap.name == "ITERATES_OVER_COLUMNS"
